from fastapi import APIRouter, Depends

from app.auth import (
    LoginRequest,
    LoginResponse,
    User,
    authenticate,
    create_token,
    get_current_user,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/login")
def login(body: LoginRequest) -> LoginResponse:
    user = authenticate(body.username, body.password)
    return LoginResponse(token=create_token(user), user=user)


@router.get("/me")
def me(user: User = Depends(get_current_user)) -> User:
    return user


@router.post("/logout", status_code=204)
def logout(user: User = Depends(get_current_user)) -> None:
    # Tokens are stateless for this demo: the client simply forgets its token.
    return None
