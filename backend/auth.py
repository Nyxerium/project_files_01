import logging
from datetime import datetime, timedelta, timezone
from pydantic import BaseModel, Field
from jose import jwt, JWTError
from fastapi import Header, HTTPException
from config import (
	MOCK_USERS, JWT_SECRET_KEY, JWT_ALGORITHM, JWT_EXPIRE_HOURS,
	MSG_INVALID_CREDENTIALS, MSG_NOT_AUTHORIZED,
	MSG_NO_TOKEN, MSG_TOKEN_BAD_FORMAT, MSG_TOKEN_INVALID,
)

logger = logging.getLogger("auth")


class LoginRequest(BaseModel):
	username: str = Field(min_length=1, max_length=30)
	password: str = Field(min_length=1, max_length=50)


class LoginResponse(BaseModel):
	token: str
	username: str
	role: str


def authenticate_user(username: str, password: str) -> dict:
	user_data = MOCK_USERS.get(username)

	# Gleiche Fehlermeldung bei unbekanntem User UND falschem Passwort
	# verhindert User-Enumeration
	if user_data is None or user_data["password"] != password:
		logger.warning("Login failed for username='%s'", username)
		raise HTTPException(status_code=401, detail=MSG_INVALID_CREDENTIALS)

	if user_data["role"] != "agent":
		logger.warning("User '%s' has role '%s' - not authorized", username, user_data["role"])
		raise HTTPException(status_code=403, detail=MSG_NOT_AUTHORIZED)

	logger.info("Login success for username='%s', role='%s'", username, user_data["role"])
	return {"username": username, "role": user_data["role"]}


def create_access_token(username: str, role: str) -> str:
	expires_at = datetime.now(timezone.utc) + timedelta(hours=JWT_EXPIRE_HOURS)
	payload = {
		"sub": username,
		"role": role,
		"exp": expires_at,
	}
	return jwt.encode(payload, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)


def decode_token(token: str) -> dict:
	try:
		payload = jwt.decode(token, JWT_SECRET_KEY, algorithms=[JWT_ALGORITHM])
		if "sub" not in payload or "role" not in payload:
			raise HTTPException(status_code=401, detail=MSG_TOKEN_INVALID)
		return payload
	except JWTError as error:
		logger.warning("Token decode failed: %s", error)
		raise HTTPException(status_code=401, detail=MSG_TOKEN_INVALID)


def get_current_user(authorization: str = Header(default=None)) -> dict:
	if authorization is None:
		raise HTTPException(status_code=401, detail=MSG_NO_TOKEN)

	if not authorization.startswith("Bearer "):
		raise HTTPException(status_code=401, detail=MSG_TOKEN_BAD_FORMAT)

	token = authorization[7:]
	payload = decode_token(token)

	return {"username": payload["sub"], "role": payload["role"]}
