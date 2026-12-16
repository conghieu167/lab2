"""Seed/reset or launch all three local MedFlow services."""
import argparse
import multiprocessing
import os
from backend.config import DB_PATH, HOST
from backend.seed import seed_lab

def serve(target, port):
    import uvicorn
    bind = '0.0.0.0' if port == 5000 and os.environ.get('MEDFLOW_PUBLIC_ACCESS') == '1' else HOST
    uvicorn.run(target, host=bind, port=port, log_level='info')

def main():
    parser = argparse.ArgumentParser(description='Run the MedFlow Clinic benchmark')
    parser.add_argument('--seed-only', action='store_true')
    parser.add_argument('--reset', action='store_true')
    parser.add_argument('--serve', action='store_true')
    parser.add_argument('--public', action='store_true', help='Serve the UI and gateway on all IPv4 interfaces via port 5000')
    args = parser.parse_args()
    if args.public:
        os.environ['MEDFLOW_PUBLIC_ACCESS'] = '1'
    if args.reset or args.seed_only or not DB_PATH.exists():
        seed_lab(reset=args.reset)
    if args.seed_only or (args.reset and not args.serve):
        return
    services = [('backend.app_main:app', 5000), ('backend.app_graphql:app', 5001), ('backend.app_external:app', 5002)]
    processes = [multiprocessing.Process(target=serve, args=service) for service in services]
    try:
        for process in processes: process.start()
        while all(process.is_alive() for process in processes):
            processes[0].join(timeout=0.5)
        raise SystemExit('A MedFlow service stopped unexpectedly')
    except KeyboardInterrupt:
        pass
    finally:
        for process in processes:
            if process.is_alive(): process.terminate()
        for process in processes: process.join()

if __name__ == '__main__':
    multiprocessing.freeze_support()
    main()
