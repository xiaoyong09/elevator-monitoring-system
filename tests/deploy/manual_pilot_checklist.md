# Manual Pilot Deployment Checklist

## Environment

- [ ] Python 3.10+ installed
- [ ] Node.js 18+ installed
- [ ] `pip install -r requirements.txt` completed
- [ ] `cd frontend && npm install` completed

## Deployment Assets

- [ ] `deploy\windows\check_env.bat` exists
- [ ] `deploy\windows\build_frontend.bat` exists
- [ ] `deploy\windows\start_backend.bat` exists
- [ ] Root `启动系统.bat` calls the deployment entrypoint and opens the browser or shows the local URL

## Runtime Checks

- [ ] `deploy\windows\check_env.bat` passes
- [ ] `deploy\windows\build_frontend.bat` passes
- [ ] `deploy\windows\start_backend.bat` starts the app
- [ ] `/health` returns 200
- [ ] `/docs` loads

## Pilot Readiness

- [ ] At least one sample elevator can be created
- [ ] Deployment guide matches actual commands
- [ ] Test record template is ready for field use
- [ ] Pilot acceptance checklist is ready for sign-off
