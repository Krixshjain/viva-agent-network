FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

ENV VIVA_HOST=0.0.0.0
ENV VIVA_ALLOWED_HOSTS=*
# Lets people testing the live site use every button. Remove this line to need the key again.
ENV VIVA_PUBLIC_DEMO=true
ENV PORT=7860

EXPOSE 7860
CMD ["python", "-u", "run.py", "serve"]
