# Hugging Face Space (Docker SDK): the API with the model engine, serving the built web app.
# Built from the folder that deploy/hf/stage.py writes, not from the repository root.
FROM python:3.12-slim

# LightGBM needs the OpenMP runtime.
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

# Spaces run the container as user 1000.
RUN useradd -m -u 1000 user
WORKDIR /home/user/app

COPY --chown=user requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY --chown=user . .
RUN mkdir -p data/processed && chown -R user data
USER user

# Signup off: visitors sign in with the demo users (DEMO_PASSWORD, a Space secret).
# MALLOC_ARENA_MAX=2 keeps glibc from reserving memory per thread (the engine peaks near 1 GB).
ENV PYTHONUNBUFFERED=1 PYTHONPATH=/home/user/app ENGINE=model PORT=7860 SIGNUP=0 \
    COOKIE_SECURE=1 FORWARDED_ALLOW_IPS=* MALLOC_ARENA_MAX=2
EXPOSE 7860
CMD ["sh", "-c", "exec uvicorn --app-dir backend app.main:app --host 0.0.0.0 --port $PORT"]
