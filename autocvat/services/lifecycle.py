"""services.lifecycle: legacy-compatible services with explicit shared runtime injection.

No exec or copied module globals: bind(runtime) returns the same public callables.
Cross-service calls resolve through runtime so existing server monkeypatches remain valid.
"""

def bind(_autocvat):

    def check_or_free_port(host: str, port: int, force_restart: bool = False) -> bool:
        """Kiểm tra xem cổng đã có tiến trình nào chiếm dụng chưa.
        Báo khi AutoCVAT đã chạy. Chỉ giải phóng cổng khi có yêu cầu --restart.
        """
        import socket
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(0.6)
            if s.connect_ex((host, port)) == 0:
                if not force_restart:
                    try:
                        import urllib.request, json
                        req = urllib.request.Request(f"http://{host}:{port}/health")
                        with urllib.request.urlopen(req, timeout=1.0) as resp:
                            data = json.loads(resp.read().decode())
                            if resp.status == 200 and str(data.get("service", "")).startswith("AutoCVAT Assistant API Server"):
                                print("\n" + "=" * 68)
                                print(f"[INFO] AutoCVAT Server HIEN DANG CHAY va san sang tai http://{host}:{port}!")
                                print(f"   Dich vu   : {data.get('service')} (v{data.get('version')})")
                                print(f"   Trang thai: Online ({data.get('device_name', 'OK')})")
                                print("   => Ban da co the mo trang CVAT va su dung ngay ma khong can bat lai!")
                                print("   (De khoi dong lai tu dau, hay them tham so --restart hoac tat tien trinh cu)")
                                print("=" * 68 + "\n")
                                return False
                    except Exception:
                        pass
                    raise SystemExit(f"[AutoCVAT Server] Cong {port} dang duoc su dung: {host}:{port}.")

                print(f"[AutoCVAT Server] Cong {port} dang bi chiem boi tien trinh cu. Dang tu dong giai phong...")
                try:
                    out = _autocvat.subprocess.check_output(
                        f"netstat -ano | findstr :{port} | findstr LISTENING", shell=True,
                        creationflags=_autocvat._NO_CONSOLE_WINDOW,
                    ).decode()
                    for line in out.strip().splitlines():
                        parts = line.strip().split()
                        if len(parts) >= 5:
                            old_pid = int(parts[-1])
                            if old_pid != _autocvat.os.getpid():
                                _autocvat.subprocess.run(
                                    ["taskkill", "/F", "/PID", str(old_pid)], capture_output=True,
                                    creationflags=_autocvat._NO_CONSOLE_WINDOW,
                                )
                    _autocvat.time.sleep(1)
                except Exception as e:
                    print(f"[AutoCVAT Server] Canh bao giai phong cong: {e}")
        return True


    def _start_background_server(args: _autocvat.argparse.Namespace) -> None:
        script = _autocvat.Path(_autocvat.__file__).resolve()
        log_path = script.parent / "scratch" / "autocvat_server.log"
        command = [
            _autocvat.sys.executable, "-u", str(script),
            "--host", args.host, "--port", str(args.port), "--sam3-port", str(args.sam3_port),
            "--profile", _autocvat.PROFILE_NAME,
        ]
        if args.no_sam3_worker:
            command.append("--no-sam3-worker")
        if args.reload:
            command.append("--reload")

        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("ab") as log:
            process = _autocvat.subprocess.Popen(
                command, cwd=str(script.parent), stdin=_autocvat.subprocess.DEVNULL,
                stdout=log, stderr=_autocvat.subprocess.STDOUT,
                creationflags=_autocvat._BACKGROUND_SERVER_FLAGS, start_new_session=_autocvat.os.name != "nt",
            )
        print(f"[AutoCVAT Server] Dang khoi dong nen (PID {process.pid}) tai http://{args.host}:{args.port}")
        print(f"[AutoCVAT Server] Log: {log_path}")


    return {
        "check_or_free_port": check_or_free_port,
        "_start_background_server": _start_background_server,
    }
