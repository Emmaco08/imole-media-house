import os
from app import create_app

# Vercel Python serverless WSGI entrypoint
app = create_app(os.getenv('FLASK_ENV', 'production'))
