"""Entry point. Without options the desktop app starts; -dashboard or -host run headless."""
import argparse, os, sys, time

def attach_console():
    """A windowed Windows EXE has no stdout: reuse the calling console if there is one."""
    if sys.stdout is not None: return
    target = os.devnull
    if os.name == 'nt':
        import ctypes
        if ctypes.windll.kernel32.AttachConsole(-1): target = 'CONOUT$'
    sys.stdout = sys.stderr = open(target, 'w', encoding='utf-8')

def headless(args):
    from fake_api import web
    from fake_api.manager import Manager
    manager, host = Manager(), args.host or '127.0.0.1'
    if args.token: web.TOKEN = args.token
    for item in manager.items:
        error = manager.call('start', item['id'], {'host': host})
        if error: print(error)
    try: web.start(manager, remote=host == '0.0.0.0', port=args.port)
    except OSError as e: sys.exit(f'Dashboard not started: {e}')
    print(f'Dashboard: {web.url()}  (Ctrl+C to stop)', flush=True)
    if host != '0.0.0.0' and not args.no_browser: web.open_browser()
    try:
        while True: time.sleep(1)
    except KeyboardInterrupt: pass

def main():
    attach_console()
    p = argparse.ArgumentParser(description='{fake:api} server')
    p.add_argument('-dashboard', '--dashboard', action='store_true', help='headless: web dashboard only')
    p.add_argument('-host', '--host', choices=['localhost', '127.0.0.1', '0.0.0.0'], help='headless: address to listen on')
    p.add_argument('-port', '--port', type=int, default=8765, help='dashboard port (default 8765)')
    p.add_argument('-token', '--token', help='fixed access token instead of a random one')
    p.add_argument('-no-browser', '--no-browser', action='store_true', help='do not open a browser')
    args = p.parse_args()
    if args.dashboard or args.host: return headless(args)
    from fake_api.app import main as gui
    gui()

if __name__ == '__main__':
    main()
