# IMPLEMENTATION OF OBSOLETE PROTOCOL HTTP/1.0 client (RECREATIONAL PROGRAMMING)
# The purpose is not writing "pretty" code but to understand, more or less, what is HTTP/1.0 about
# Followed by RFC1945
# What's left: Error handling, cache logic, parsing mostly sucks. Probably would work on that after own http 1.0 server
import argparse
from datetime import datetime
import re
from enum import Enum, StrEnum
from dataclasses import dataclass
import socket

import gzip
import zlib

ADDR_FAMILY = socket.AF_INET
STREAM = socket.SOCK_STREAM
HTTP_PORT = 80

# http: // host [ : port ][ / path ][ ? query ][ # fragment ]
# HOSTNAMES ARE CASE INSENSITIVE
# EMPTY ABS_PATH IS /, PORT is 80
CRLF = "\r\n"
HEADER_BODY_SPLIT = CRLF * 2

http_url_regex = re.compile(
    r"(http://)?(?P<host>[^:/ ]+)(:(?P<port>\d+))?(?P<path>[^?# ]*)"
    r"(\?(?P<query>[^# ]*))?(#(?P<fragment>.*))?"
)
header_regex = re.compile(r"(?P<name>[^:]+): (?P<value>.*)")
status_line_regex = re.compile(
    r"^HTTP/(?P<major>\d+)\.(?P<minor>\d+)\s+(?P<code>\d{3})\s+(?P<reason>.*)$"
)

# Date time formats
# Sun, 06 Nov 1994 08:49:37 GMT  ; RFC 822, updated by RFC 1123
# Sunday, 06-Nov-94 08:49:37 GMT ; RFC 850, obsoleted by RFC 1036
# Sun Nov  6 08:49:37 1994        ; ANSI C's asctime() format
# date handling
dt_rfc1123 = "%a, %d %b %Y %H:%M:%S GMT"
dt_rfc850 = "%A, %d-%b-%y %H:%M:%S GMT"
dt_asctime = "%a %b %d %H:%M:%S %Y"

DATE_FORMATS = [dt_rfc1123, dt_rfc850, dt_asctime]

# Content codings
# Accept-Encoding: x-gzip, x-compress, CASE INSENSITIVE
# Implement gzip and compress
def compress_with_gzip(data: bytes) -> bytes:
    return gzip.compress(data)

def decompress_with_gzip(data: bytes) -> bytes:
    return gzip.decompress(data) 

def compress_with_zlib(data: bytes) -> bytes:
    return zlib.compress(data)

def decompress_with_zlib(data: bytes) -> bytes:
    return zlib.decompress(data)

# Full request = RequestLine *(GeneralHeader | RequestHeader | EntityHeader) CRLF [ EntityBody ]
# Full-Response = Status-Line *(GeneralHeader | ResponseHeader | EntityHeader) CRLF [ EntityBody ]


###############################################
# SINCE IT CLIENT IT SHOULD
# Recognize the format of the Status-Line for responses
# understand any valid response in the format of HTTP/1.0

class RequestMethod(StrEnum):
    GET = "GET"
    POST = "POST"
    PUT = "PUT"
    DELETE = "DELETE"
    HEAD = "HEAD"


class HttpVersion(Enum):
    MAJOR_VERSION = 1
    MINOR_VERSION = 0
    REPR = "HTTP/1.0"


@dataclass
class RequestLine:
    method: str
    target: str
    proto_ver: str

    def __str__(self) -> str:
        return f"{self.method} {self.target} {self.proto_ver}"


# Based on http 1.0 rfc status line could include only version if response from http 0.9 server
@dataclass
class StatusLine:
    proto_ver: str
    status_code: int | None
    reason_phrase: str | None

    def __str__(self) -> str:
        return f"{self.proto_ver} {self.status_code} {self.reason_phrase}"

def build_http_request(method: str, target: str, proto_ver: str, headers: dict, body: str) -> bytes:
    req_line = RequestLine(method=method, target=target, proto_ver=proto_ver)
    headers = f"{CRLF}".join(f"{k}: {v}" for k, v in headers.items())
    return f"{req_line}{CRLF}{headers}{HEADER_BODY_SPLIT}{body}".encode("utf-8")

def parse_status_line(line: str):
    m = status_line_regex.match(line)
    if not m:
        # fallback to HTTP/0.9 → no status line, just body
        return {"version": "0.9", "code": None, "reason": None}

    return StatusLine(proto_ver=f"HTTP/{m.group('major')}.{m.group('minor')}", status_code=int(m.group("code")), reason_phrase=m.group("reason").strip())

def parse_response_headers(splitted_response: list[str]):
    headers = {}
    for line in splitted_response:
        line = line.split(": ")
        headers[line[0].lower()] = line[1].strip() # http headers are case-insensetive
    return headers

def parse_date_format(date: str):
    for date_format in DATE_FORMATS:
        try:
            dt = datetime.strptime(date, date_format)
            return dt
        except ValueError:
            continue
    return None

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("uri")
    parser.add_argument("headers", nargs="*")
    parser.add_argument("--body", nargs="?")
    parser.add_argument("--method", help="HTTP method", default="GET")
    args = parser.parse_args()

    match = re.match(http_url_regex, args.uri)

    host = args.uri.split(":")[0]
    port = args.uri.split(":")[1].split("/")[0]
    target = "/" + args.uri.split(":")[1].split("/")[1]

    # phase 1 establish connection
    sock = socket.socket(ADDR_FAMILY, STREAM)
    sock.connect((host, int(port)))
    # phase 2 send request
    # sock.sendall(b"GET / HTTP/1.0\r\n")
    # sock.sendall(b"Host: localhost\r\n")
    # sock.sendall(b"\r\n")
    request_headers = {header.split(":")[0]: header.split(":")[1] for header in args.headers}

    if args.method == RequestMethod.POST and args.body:
        request_headers["Content-Length"] = len(args.body.encode("utf-8"))

    sock.sendall(
        build_http_request(
            method=args.method,
            target=target,
            proto_ver=HttpVersion.REPR.value,
            headers=request_headers,
            body=args.body if args.body else ""
        )
    )
    # phase 3 receive response
    # HTTP/1.0 clients must:
    #   o recognize the format of the Status-Line for HTTP/1.0 responses;
    #   o understand any valid response in the format of HTTP/0.9 or
    #     HTTP/1.0.

    sock.shutdown(socket.SHUT_WR) # TCP is unreliable protocol need to hung socket WR, exhaust buffer then close

    buffer = b""
    while bytes(HEADER_BODY_SPLIT.encode()) not in buffer:
        chunk = sock.recv(4096)
        if not chunk:
            raise ConnectionError("Connection closed before headers were received")
        buffer += chunk

    header_part, body_start = buffer.split(bytes(HEADER_BODY_SPLIT.encode()), 1)
    http_response_headers = header_part.decode()
    splitted_response_headers = http_response_headers.split("\n")
    status_line = parse_status_line(splitted_response_headers[0])
    response_headers = parse_response_headers(splitted_response_headers[1:])

    date_format = parse_date_format(response_headers["date"])

    if date_format == None:
        raise Exception("Error parsing date format")

    response_buffer: bytes = body_start
    content_length = int(response_headers["content-length"])

    while len(response_buffer) < content_length:
        chunk = sock.recv(4096)
        if not chunk:
            raise ConnectionError("Connection closed too early")
        response_buffer += chunk

    encoding = response_headers.get("content-encoding", None)
    if encoding:
        if encoding == "gzip":
            response_body = decompress_with_gzip(response_buffer)
        elif encoding == "deflate":
            response_body = decompress_with_zlib(response_buffer)
    else:
        response_body = response_buffer.decode()

    if args.method != RequestMethod.HEAD:
        print(response_body)

    # phase 4 With http 1.0 we must close connection at the end every time
    sock.close()
    exit(0)
