# Testing

Backend: `cd backend; ..\.venv\Scripts\python -m pytest -q`
Frontend: `cd frontend; npx tsc --noEmit; npm run build; npm run test`

tsconfig relaxes `noUnusedLocals`/`noUnusedParameters` so unused imports do not block a first build; tighten them once the build is green.
Playwright e2e tests are not part of this drop.
