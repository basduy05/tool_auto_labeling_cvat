"""Password protection for a publicly forwarded ACE server, including every API route."""
import base64
import hashlib
import hmac


class JudgeAccess:
    def __init__(self, app, username, password_sha256):
        self.app, self.username, self.password_sha256 = app, username, password_sha256

    async def __call__(self, scope, receive, send):
        if scope['type'] not in ('http', 'websocket'):
            return await self.app(scope, receive, send)
        headers = dict(scope.get('headers', []))
        valid = False
        try:
            kind, token = headers.get(b'authorization', b'').decode('ascii').split(' ', 1)
            if kind.lower() == 'basic':
                user, password = base64.b64decode(token, validate=True).decode('utf-8').split(':', 1)
                valid = (hmac.compare_digest(user.encode(), self.username.encode()) and
                         hmac.compare_digest(hashlib.sha256(password.encode()).hexdigest(), self.password_sha256))
        except (ValueError, UnicodeError):
            pass
        if not valid:
            if scope['type'] == 'websocket':
                return await send({'type':'websocket.close','code':1008})
            await send({'type':'http.response.start','status':401,'headers':[
                (b'www-authenticate',b'Basic realm="PAL5 judging", charset="UTF-8"'),
                (b'cache-control',b'no-store'),(b'content-type',b'text/plain; charset=utf-8')]})
            return await send({'type':'http.response.body','body':b'Authentication required.'})
        # A foreign website must not read judge data or write using cached Basic auth.
        origin = headers.get(b'origin')
        if origin:
            from urllib.parse import urlsplit
            if urlsplit(origin.decode('latin-1')).netloc.lower() != headers.get(b'host',b'').decode('latin-1').lower():
                await send({'type':'http.response.start','status':403,'headers':[(b'content-type',b'text/plain')]})
                return await send({'type':'http.response.body','body':b'Cross-origin request blocked.'})
        if scope.get('path') == '/' and scope.get('method') in ('GET','HEAD'):
            await send({'type':'http.response.start','status':307,'headers':[(b'location',b'/m31/ace/app')]})
            return await send({'type':'http.response.body','body':b''})
        return await self.app(scope, receive, send)
