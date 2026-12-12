"""Local PWA demo entry point. Uses only synthetic in-memory data and model replies."""
import argparse


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port',type=int,default=8000)
    parser.add_argument('--origin',help='Local frontend origin; defaults to this server')
    args=parser.parse_args()
    if not 1<=args.port<=65535:parser.error('port must be between 1 and 65535')
    from .api import create_app,ApiSettings
    from .pwa_demo import demo_service
    import uvicorn
    # Explicit settings avoid importing the real project .env/Secrets into the demo.
    settings=ApiSettings(origin=args.origin or f'http://localhost:{args.port}',demo=True)
    settings.validate()
    app=create_app(demo_service(),settings)
    uvicorn.run(app,host='127.0.0.1',port=args.port,access_log=False,proxy_headers=False)


if __name__=='__main__':main()
