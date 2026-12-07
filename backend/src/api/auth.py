import hmac

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from src.services.accounts import AccountError, SESSION_SECONDS


# the signed session cookie the browser keeps after sign in
COOKIE = "smartoffice_session"


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=1, max_length=320)
    password: str = Field(min_length=1, max_length=1024)


# refuses requests that come from another website
def same_origin(request):
    if request.headers.get("origin") != f"{request.url.scheme}://{request.url.netloc}":
        raise AccountError(403, "invalid_origin", "Send the request from the application origin")


# route guards that find who is signed in from the session cookie
class BrowserAuth:
    def __init__(self, accounts):
        self.accounts = accounts

    async def current(self, request: Request):
        return await self.accounts.restore(request.cookies.get(COOKIE))

    # for changes the request must also come from our page and carry the csrf token
    async def write(self, request: Request):
        actor = await self.current(request)
        same_origin(request)
        token = request.headers.get("x-csrf-token", "").encode()
        if not hmac.compare_digest(token, actor.csrf_token.encode()):
            raise AccountError(403, "invalid_csrf", "Refresh the session and try again")
        return actor

    # only managers get past this one
    async def manager(self, request: Request):
        actor = await self.current(request)
        self.accounts.require_manager(actor)
        return actor


def routes(auth):
    router = APIRouter(prefix="/api/auth")

    # checks the password and sets the session cookie that javascript cannot read
    @router.post("/login")
    async def login(data: Login, request: Request, response: Response):
        same_origin(request)
        actor, cookie = await auth.accounts.login(data.email, data.password)
        response.set_cookie(COOKIE, cookie, max_age=SESSION_SECONDS, httponly=True,
                            secure=request.url.scheme == "https", samesite="lax")
        return actor.public()

    @router.get("/me")
    async def me(actor=Depends(auth.current)):
        return actor.public()

    @router.post("/logout", status_code=204)
    async def logout(request: Request, actor=Depends(auth.write)):
        await auth.accounts.logout(actor)
        response = Response(status_code=204)
        response.delete_cookie(COOKIE, httponly=True, secure=request.url.scheme == "https", samesite="lax")
        return response

    return router
