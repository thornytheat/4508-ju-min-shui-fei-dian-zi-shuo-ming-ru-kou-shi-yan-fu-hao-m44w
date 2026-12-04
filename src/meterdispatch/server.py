from hashlib import sha256
from hmac import compare_digest
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from sqlite3 import OperationalError
from urllib.parse import unquote, urlsplit, parse_qsl

from .settings import QUERY_ROUTE
from .storage import Fault, canonical, record
from .launch_guard.contracts import Reader


def index_secret(value):
    if not isinstance(value, str) or not value:
        return b''
    return sha256(value.encode()).digest()


def bearer(header):
    parts=header.split()
    if len(parts)!=2 or parts[0].lower()!='bearer':
        return b''
    return index_secret(parts[1])


class HttpService:
    def __init__(self, desk, operator='', identities=None):
        self.service=desk
        self.admin=index_secret(operator)
        self.directory={index_secret(secret):Reader.decode(profile) for secret,profile in (identities or {}).items()}
        self.workflows=('stage','publish','cancel','rollback')

    def access(self, key):
        if key == '':
            return Reader()
        found=bearer(key)
        if owner:=self.directory.get(found):
            return owner
        raise Fault('BAD_CREDENTIAL','此业务访问令牌不可用',401)

    def routes(self):
        exposed=['GET /healthz','GET /routes','GET /api/editions','GET /api/receipt/{id}','POST '+QUERY_ROUTE]
        return {'routes':exposed+['POST /api/changes/'+step for step in self.workflows]}

    def dispatch(self, method, path, body=None, credential=''):
        endpoint=urlsplit(path)
        route=endpoint.path.rstrip('/') or '/'
        if method=='POST':
            if route==QUERY_ROUTE:
                return self.service.query(body,self.access(credential))
            prefix='/api/changes/'
            if route.startswith(prefix) and (op:=route[len(prefix):]) in self.workflows:
                if not self.admin or not compare_digest(bearer(credential),self.admin):
                    raise Fault('OPERATOR_REQUIRED','此路由需要签发人员权限',403)
                return self.service.apply(op,body)
        if method=='GET':
            if route=='/healthz':
                available=all(len(group)>0 for group in self.service.editions().values())
                return dict(service='meterdispatch',status='ok' if available else 'empty')
            if route=='/routes':
                return self.routes()
            if route=='/api/editions':
                try:
                    filters=dict(parse_qsl(endpoint.query,max_num_fields=16))
                except ValueError as bad:
                    raise Fault('BAD_QUERY','查询字符串字段过多',400) from bad
                return self.service.editions(filters.get('channel'))
            if route.startswith('/api/receipt/'):
                return self.service.receipt(unquote(route.split('/',3)[-1]),self.access(credential))
        raise Fault('NO_ROUTE','未知业务路径',404)


def body_from(stream, labels):
    number=labels.get('Content-Length','')
    if not number.isascii() or not number.isdecimal() or len(number)>7:
        raise Fault('BAD_LENGTH','无效请求体大小',400)
    size=int(number)
    if size==0 or size>1024**2:
        raise Fault('BAD_LENGTH','请求体须大于零且小于等于 1 MiB',413)
    if labels.get_content_type()!='application/json':
        raise Fault('BAD_CONTENT_TYPE','只接受 application/json',415)
    try:
        payload=json.loads(stream.read(size))
    except (ValueError,UnicodeError) as issue:
        raise Fault('INVALID_JSON','JSON 内容无法解码',400) from issue
    return record(payload)


def serve(desk, host, port, stop=None):
    identity=record(json.loads(os.getenv('SERVICE_READERS') or '{}'))
    api=HttpService(desk,os.getenv('SERVICE_OPERATOR_KEY',''),identity)

    class ServerHandler(BaseHTTPRequestHandler):
        def reply(self):
            code=HTTPStatus.OK
            try:
                submitted=body_from(self.rfile,self.headers) if self.command=='POST' else None
                result=api.dispatch(self.command,self.path,submitted,self.headers.get('Authorization',''))
            except (Fault,OperationalError) as issue:
                code=issue.status if isinstance(issue,Fault) else HTTPStatus.SERVICE_UNAVAILABLE
                reason=issue.reason if isinstance(issue,Fault) else 'STORE_BUSY'
                result={'error':reason,'message':str(issue) if isinstance(issue,Fault) else '登记册暂时不可写'}
            packet=canonical(result).encode()
            try:
                self.send_response(code)
                self.send_header('Content-Type','application/json; charset=utf-8')
                self.send_header('Cache-Control','no-store')
                self.send_header('Content-Length',str(len(packet)))
                self.end_headers()
                self.wfile.write(packet)
            except (ConnectionResetError,BrokenPipeError):
                self.close_connection=True

        do_GET=do_POST=reply

    with ThreadingHTTPServer((host,port),ServerHandler) as endpoint:
        print(f'meterdispatch HTTP service listening {endpoint.server_address}',flush=True)
        endpoint.serve_forever()
