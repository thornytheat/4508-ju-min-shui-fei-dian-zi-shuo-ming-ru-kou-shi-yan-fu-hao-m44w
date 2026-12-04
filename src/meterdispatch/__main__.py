import argparse
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import sys

from .desk import SearchDesk
from .settings import default_sample, disturbance_sample, read
from .storage import Fault
from .server import serve
from .launch_guard.contracts import Reader


def show(data, stream=sys.stdout):
    stream.write(json.dumps(data, indent=2, ensure_ascii=False, separators=(',', ': '))+'\n')


def demonstration(noisy):
    raw = read(default_sample())
    next_ = read(disturbance_sample())
    principal = Reader.decode(raw['reader'])
    with TemporaryDirectory(prefix='term-replay-') as stash:
        address = Path(stash,'history.sqlite3')
        atlas = SearchDesk(address, clock=lambda: next_['clock'])
        atlas.seed()
        earlier = atlas.query(raw['query'], principal)
        if not noisy:
            return earlier
        changes = []
        for current in next_['steps']:
            completed = atlas.apply(current['action'], current['payload'])
            changes.append(completed)
        reopened = SearchDesk(address, clock=lambda: next_['clock'])
        current = reopened.query(next_['query'], principal)
        try:
            reopened.receipt(earlier['id'],principal)
        except Fault as expired:
            status = expired.reason
        else:
            status = 'CURRENT'
        return dict(changes=changes,before=earlier,after_reopen=current,previous_receipt=status)


def build_parser():
    cli = argparse.ArgumentParser(prog='python -m meterdispatch', description='居民水费电子说明入口实验')
    cli.add_argument('--db', default=os.getenv('SERVICE_DB') or 'state/register.sqlite3')
    sections = cli.add_subparsers(required=True,dest='verb')
    sections.add_parser('seed',help='加载业务登记册').add_argument('--file')
    sections.add_parser('demo',help='试跑工作流程').add_argument('--dirty',action='store_true')
    sections.add_parser('editions',help='查看签发历史').add_argument('--channel')
    for name in ('stage','publish','cancel','rollback'):
        sections.add_parser(name).add_argument('--file',required=True)
    for name in ('route-statement', 'receipt'):
        reader = sections.add_parser(name)
        credential = reader.add_mutually_exclusive_group()
        credential.add_argument('--reader')
        credential.add_argument('--use-sample-reader',action='store_true')
        if name=='receipt':
            reader.add_argument('id')
        else:
            reader.add_argument('--file',required=True,help='经过互斥分配与信号熔断核验的查阅入口')
    backend = sections.add_parser('serve')
    backend.add_argument('--port',type=int,default=8000)
    backend.add_argument('--host',default='127.0.0.1')
    backend.add_argument('--seed',action='store_true')
    return cli


def action(workspace, args):
    if args.verb=='seed':
        return workspace.seed(args.file)
    if args.verb=='serve':
        if args.seed:
            workspace.seed()
        return serve(workspace,args.host,args.port)
    if args.verb=='editions':
        return workspace.editions(args.channel)
    if args.verb in ('stage','publish','cancel','rollback'):
        return workspace.apply(args.verb,read(args.file))
    if args.use_sample_reader:
        user = Reader.decode(read(default_sample())['reader'])
    elif args.reader:
        user = Reader.decode(read(args.reader))
    else:
        user = Reader()
    return workspace.receipt(args.id,user) if args.verb=='receipt' else workspace.query(read(args.file),user)


def main():
    args = build_parser().parse_args()
    try:
        out = demonstration(args.dirty) if args.verb=='demo' else action(SearchDesk(args.db),args)
    except Fault as error:
        show(dict(error=error.reason,message=str(error)),sys.stderr)
        return 1
    if out is not None:
        show(out)
    return 0


if __name__=='__main__':
    raise SystemExit(main())
