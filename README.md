Tyre Retread Management - Django scaffold (demo)

Quick start:
1. Create a Python virtualenv and activate it.
2. pip install -r requirements.txt
3. Update tyre_retread_project/settings.py DATABASES with your MySQL credentials or use sqlite for quick demo.
4. python manage.py makemigrations && python manage.py migrate
5. Create superuser: python manage.py createsuperuser --username admin --email admin@example.com
   (set password to 'admin' for demo if you like - change before production)
6. python manage.py runserver

This scaffold includes the core app, models, views and standalone HTML templates (no base.html inheritance).
