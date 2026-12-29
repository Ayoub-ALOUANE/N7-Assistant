from fastapi import APIRouter, Depends

from app.auth import (
    LoginRequest,
    LoginResponse,
    RegisterRequest,
    User,
    authenticate,
    create_demo_user,
    create_token,
    get_current_user,
    migrate_demo_to_user,
    register_student,
)
from app.demo_store import demo_manager

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/demo")
def demo_login() -> LoginResponse:
    user = create_demo_user()
    return LoginResponse(token=create_token(user), user=user)


@router.post("/register", status_code=201)
def register(body: RegisterRequest) -> LoginResponse:
    user = register_student(body.username, body.display_name, body.password)
    migrate_demo_to_user(body.demo_token, user)
    return LoginResponse(token=create_token(user), user=user)


@router.post("/login")
def login(body: LoginRequest) -> LoginResponse:
    user = authenticate(body.username, body.password)
    migrate_demo_to_user(body.demo_token, user)
    return LoginResponse(token=create_token(user), user=user)


@router.get("/me")
def me(user: User = Depends(get_current_user)) -> User:
    return user


@router.post("/logout", status_code=204)
def logout(user: User = Depends(get_current_user)) -> None:
    if user.is_demo and user.demo_sid:
        demo_manager.pop_session(user.demo_sid)
    return None
