.PHONY: seed dev-backend dev-frontend test build-frontend validate-sam

seed:
	STORAGE_BACKEND=local python3 backend/scripts/seed.py --reset

dev-backend:
	STORAGE_BACKEND=local python3 backend/local_server.py

dev-frontend:
	cd frontend && npm run dev

test:
	pytest -v backend/tests

build-frontend:
	cd frontend && npm run build

validate-sam:
	sam validate --template template.yaml
