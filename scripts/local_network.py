"""IPv4 addresses suitable for sharing a local BizIT development server."""
import ipaddress
import platform
import re
import socket
import subprocess

_NETWORKS = tuple(ipaddress.ip_network(x) for x in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16','169.254.0.0/16'))


def lan_address(value):
    try:
        address = ipaddress.IPv4Address(value)
        return any(address in net for net in _NETWORKS)
    except (ValueError, TypeError):
        return False


def lan_addresses():
    candidates = []
    # Route lookup only: UDP connect does not transmit a packet.
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(('192.0.2.1', 9))
            candidates.append(sock.getsockname()[0])
    except OSError:
        pass
    # Include other active interfaces, e.g. Wi-Fi when a VPN is the default route.
    commands = {'Darwin': ['/sbin/ifconfig','-a'], 'Linux': ['ip','-o','-4','addr','show','up'], 'Windows': ['ipconfig']}
    system = platform.system()
    if system in commands:
        try:
            output = subprocess.run(commands[system], capture_output=True, text=True, errors='replace', timeout=2, check=True).stdout
            pattern = r'(?im)IPv4[^\n]*?:\s*(\d+\.\d+\.\d+\.\d+)' if system == 'Windows' else r'\binet\s+(\d+\.\d+\.\d+\.\d+)'
            candidates.extend(re.findall(pattern, output))
        except (OSError, subprocess.SubprocessError):
            pass
    try:
        candidates.extend(socket.gethostbyname_ex(socket.gethostname())[2])
    except OSError:
        pass
    return list(dict.fromkeys(ip for ip in candidates if lan_address(ip)))


def lan_urls(port):
    return [f'http://{ip}:{port}/' for ip in lan_addresses()]
