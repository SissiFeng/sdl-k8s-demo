# Deploy to Railway

Railway builds directly from the Dockerfile and injects `$PORT` automatically.

## Steps

```bash
# 1. Install Railway CLI
brew install railway

# 2. Login
railway login

# 3. Deploy
railway up
```

Railway will build the image, expose the service on a public URL, and restart on failure.

## Live Demo

> Placeholder — add your Railway URL here after first deploy: `https://<your-app>.up.railway.app`

## Notes

- Railway free tier provides ~500 hours/month — enough for demos and portfolio projects.
- The app uses `$PORT` (injected by Railway) with a fallback to `8000` for local runs.
- No Kubernetes or local tooling required; everything runs in Railway's managed infrastructure.
