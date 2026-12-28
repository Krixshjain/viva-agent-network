FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

ENV VIVA_HOST=0.0.0.0
ENV VIVA_ALLOWED_HOSTS=*
ENV PORT=8000

EXPOSE 8000
CMD ["python", "-u", "run.py", "serve"]
