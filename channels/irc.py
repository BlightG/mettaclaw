import socket, threading, random, time, textwrap

_running = False
_sock = None
_sock_lock = threading.Lock()
_last_message = ""
_msg_lock = threading.Lock()
_channel = None
_connected = False
_stop_event = threading.Event()
_thread = None
_HEARTBEAT_INTERVAL = 60
_HEARTBEAT_TIMEOUT = 30

def _send(cmd):
    with _sock_lock:
        if _sock:
            _sock.sendall((cmd + "\r\n").encode())
    if not cmd.startswith(("PING ", "PONG ")):
        time.sleep(1)

def _set_last(msg):
    global _last_message
    with _msg_lock:
        if _last_message == "":
            _last_message = msg
        else:
            _last_message = _last_message + " | " + msg

def getLastMessage():
    global _last_message
    with _msg_lock:
        tmp = _last_message
        _last_message = ""
        return tmp

def _irc_loop(channel, server, port, nick):
    global _sock, _connected
    while not _stop_event.is_set():
        sock = None
        try:
            print(f"[IRC] Connecting to {server}:{port}", flush=True)
            sock = socket.create_connection((server, port), timeout=15)
            sock.settimeout(1)
            with _sock_lock:
                _sock = sock
            _send(f"NICK {nick}")
            _send(f"USER {nick} 0 * :{nick}")
            pending = b""
            heartbeat = None
            next_heartbeat = time.monotonic() + _HEARTBEAT_INTERVAL
            heartbeat_deadline = None
            while not _stop_event.is_set():
                now = time.monotonic()
                if heartbeat is not None and now >= heartbeat_deadline:
                    raise ConnectionError("Server did not answer client PING within 30 seconds")
                if heartbeat is None and now >= next_heartbeat:
                    heartbeat = f"mettaclaw-{time.monotonic_ns()}"
                    _send(f"PING :{heartbeat}")
                    heartbeat_deadline = time.monotonic() + _HEARTBEAT_TIMEOUT
                    print("[IRC] Client heartbeat sent; waiting for PONG", flush=True)
                try:
                    data = sock.recv(4096)
                except socket.timeout:
                    # Silence alone does not mean the IRC connection failed.
                    continue
                if not data:
                    raise ConnectionError("Server closed the connection")
                pending += data
                # TCP reads can contain partial lines or several IRC messages.
                while b"\r\n" in pending:
                    raw, pending = pending.split(b"\r\n", 1)
                    line = raw.decode(errors="replace")
                    if line.startswith("PING "):
                        _send("PONG " + line.partition(" ")[2])
                        print("[IRC] Replied to server PING", flush=True)
                        continue
                    if line.startswith("ERROR"):
                        raise ConnectionError(line)
                    parts = line.split()
                    command = parts[1] if line.startswith(":") and len(parts) > 1 else (parts[0] if parts else "")
                    if command == "PONG":
                        if heartbeat is not None and parts[-1].lstrip(":") == heartbeat:
                            heartbeat = None
                            next_heartbeat = time.monotonic() + _HEARTBEAT_INTERVAL
                            print("[IRC] Client heartbeat confirmed", flush=True)
                    elif len(parts) > 1 and parts[1] == "001":
                        _connected = True
                        _send(f"JOIN {channel}")
                    elif len(parts) > 1 and parts[1] == "433":
                        # Keep one identity while the server retires an old connection.
                        raise ConnectionError(f"Nickname {nick} is still in use; waiting to retry")
                    elif line.startswith(":") and " JOIN " in line:
                        sender = line[1:].split("!", 1)[0]
                        if sender.lower() == nick.lower():
                            print(f"[IRC] Joined {channel} as {nick}", flush=True)
                    elif line.startswith(":") and " PRIVMSG " in line:
                        prefix, trailing = line[1:].split(" PRIVMSG ", 1)
                        if " :" not in trailing:
                            print("[IRC] Ignored malformed chat message", flush=True)
                            continue
                        sender = prefix.split("!", 1)[0]
                        msg = trailing.split(" :", 1)[1]
                        _set_last(f"{sender}: {msg}")
                        print(f"[IRC] Received from {sender}: {msg}", flush=True)
        except OSError as exc:
            if not _stop_event.is_set():
                print(f"[IRC] Disconnected: {exc}", flush=True)
        finally:
            with _sock_lock:
                _connected = False
                _sock = None
                if sock is not None:
                    sock.close()
        if not _stop_event.is_set():
            print("[IRC] Reconnecting in 5 seconds", flush=True)
            _stop_event.wait(5)


def start_irc(channel, server="irc.libera.chat", port=6667, nick="mettaclaw"):
    global _running, _channel, _thread
    if _thread is not None and _thread.is_alive():
        return _thread
    nick = f"{nick}{random.randint(1000, 9999)}"
    _running = True
    _channel = channel
    _stop_event.clear()
    _thread = threading.Thread(target=_irc_loop, args=(channel, server, port, nick), daemon=True)
    _thread.start()
    return _thread


def stop_irc():
    global _running
    _running = False
    _stop_event.set()
    if _thread is not None:
        _thread.join(timeout=2)


def send_message(text):
    max_len = 400
    segments = text.replace("\r", "").split("\\n")
    lines = []
    for segment in segments:
        lines.extend(textwrap.wrap(segment, width=max_len, break_long_words=True, break_on_hyphens=False))
    for chunk in lines:
        try:
            if _connected and _channel:
                 _send(f"PRIVMSG {_channel} :{chunk}")
        except Exception as e:
            print(f"[IRC] error in send_message on channel {_channel}: {e}")
