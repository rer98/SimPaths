"""(C) Copyright 2026, by Ross Richardson

Public HTTP frontend with a bounded domain client and no private execution authority.
Configuration supplies only origin, listener, installed public code and peer identity.
@author ross richardson
"""
import argparse
import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
import sys
from time import sleep
from traceback import walk_tb

SITE=dict(name='SimPaths',subtitle='Life Course Microsimulation',logo='/static/simpaths-logo.svg',
          icon='/static/simpaths-favicon.svg')
FOOTER=(('SimPaths','https://simpaths.org'),('GitHub','https://github.com/simpaths/SimPaths'),
        ('CeMPA','https://www.microsimulation.ac.uk/'),
        ('License','https://github.com/simpaths/SimPaths/blob/main/license.txt'))

PROBE_TIMEOUT_SECONDS = 5
RETRY_INTERVAL_SECONDS = 5


def executor_ready(client, *, wait):
    from jasmine_web.batch.service_rpc import RPCRemoteError

    previous_reason = None
    while True:
        try:
            health = client.call('health')
        except (FileNotFoundError, ConnectionError, BlockingIOError, TimeoutError, EOFError) as error:
            reason = type(error).__name__
        except RPCRemoteError as error:
            if error.status not in (408, 429, 503):
                raise
            reason = f'RPC status {error.status}'
        else:
            if type(health) is not dict or type(health.get('ready')) is not bool:
                raise ValueError('Invalid executor readiness reply')
            if health['ready']:
                return True
            reason = 'executor reported ready=false'

        if reason != previous_reason:
            action = 'Waiting for' if wait else 'Could not verify'
            print(f'{action} private executor readiness ({reason}).', file=sys.stderr, flush=True)
            previous_reason = reason
        if not wait:
            return False
        sleep(RETRY_INTERVAL_SECONDS)


def create_public_application(remote,origin):
    from jasmine_web.batch.browser import create_app
    from starlette.concurrency import run_in_threadpool
    from starlette.responses import JSONResponse
    from starlette.routing import Route
    @asynccontextmanager
    async def lifespan(app):
        remote.start()
        yield  # create_app drains requests and closes the remote facade.
    app=create_app(remote,origin=origin,lifespan=lifespan,worker_status=remote.worker_status,
                   site=SITE,footer_links=FOOTER)
    async def healthz(request):
        try:
            # Include waiting for a frontend worker. A late success cannot
            # serve as the answer to this or a subsequent request.
            deadline = asyncio.get_running_loop().time() + PROBE_TIMEOUT_SECONDS
            async with asyncio.timeout_at(deadline):
                result = await run_in_threadpool(remote.health)
            ready = (asyncio.get_running_loop().time() < deadline and
                     type(result) is dict and result.get('ready') is True)
        except Exception:
            ready=False
        return JSONResponse({'ready':ready},status_code=200 if ready else 503)
    app.router.routes.append(Route('/healthz',healthz,methods=['GET']))
    return app


def main(argv=None):
    from .privilege_config import load_public_config, public_identity_check, trusted_installation, trusted_python
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=('check','preflight','wait-ready','serve'))
    parser.add_argument('--config',type=Path,required=True)
    args=parser.parse_args(argv)
    stage = 'loading public configuration'
    try:
        options=load_public_config(args.config)
        if args.command=='check':
            print('Public frontend configuration is valid. No resources contacted.')
            return 0
        stage = 'verifying the public installation'
        trusted_installation(args.config)
        trusted_python()
        trusted_installation(Path(__file__).resolve().parents[2],directory=True)
        trusted_installation(options.frontend,directory=True)
        stage = 'checking the public service identity'
        account=public_identity_check(options.executor_user)
        stage = 'loading the public RPC client'
        sys.path.insert(0,str(options.frontend))
        from jasmine_web.batch.service_rpc import RPCClient
        from jasmine_web.batch.remote_service import RemoteService
        if args.command in ('preflight', 'wait-ready'):
            stage = 'probing private executor readiness'
            client = RPCClient(options.rpc_socket, account.pw_uid, timeout=PROBE_TIMEOUT_SECONDS)
            if not executor_ready(client, wait=args.command == 'wait-ready'):
                return 1
            if args.command == 'wait-ready':
                print('Private executor reported ready. Starting the public frontend.', flush=True)
                return 0
        else:
            client = RPCClient(options.rpc_socket, account.pw_uid)
        stage = 'reading private executor capabilities'
        remote=RemoteService(client)
        if args.command=='preflight':
            print('Public identity, installed code and private executor connection verified.')
            remote.close()
            return 0
        stage = 'starting the public HTTP server'
        app=create_public_application(remote,options.origin)
        import uvicorn
        print('SimPaths Online public frontend: '+options.origin+'; private operations use Unix RPC.',flush=True)
        uvicorn.run(app,host='127.0.0.1',port=options.port,workers=1,
                    proxy_headers=True,forwarded_allow_ips='127.0.0.1',access_log=False)
        return 0
    except Exception as error:
        # Record the failing check without logging private RPC messages or configuration values.
        frame, line = list(walk_tb(error.__traceback__))[-1]
        location = f'{Path(frame.f_code.co_filename).name}:{line}'
        print(f'Public frontend setup failed while {stage} ({type(error).__name__} at {location}).',
              file=sys.stderr)
        return 1


if __name__=='__main__':
    raise SystemExit(main())
