QUEUESENSE AI - LIVE TRACKING PROTOTYPE

REQUIREMENTS
- Python 3.8+
- Internet is needed only to install Flask.
- This prototype uses SQLite and runs locally.

WINDOWS SETUP
1. Extract this ZIP to Downloads.
2. Open the extracted QueueSenseAI_LiveTracking folder.
3. Click the address bar in File Explorer, type cmd, press Enter.
4. Run:
   py -3.8 -m pip install -r requirements.txt
   py -3.8 app.py
   (If "py -3.8" does not work, use: python -m pip install -r requirements.txt
    then: python app.py)
5. Open Chrome and visit: http://127.0.0.1:5000
6. Patient booking: click Book Appointment.
7. Admin: visit http://127.0.0.1:5000/admin/login
   Demo PIN: 1234

LIVE TRACKING
After booking, the confirmation tracking page opens automatically.
It refreshes from the database every 5 seconds.
Admin changes queue status from the Admin dashboard.
Open the patient tracking link in another browser tab to see updates.

IMPORTANT LIMITATIONS
- Estimated wait is a simple estimate based on patients ahead and 10 minutes per patient.
  It is not a guaranteed time and is not machine-learning prediction.
- This starter prototype does not send real SMS yet. It deliberately does not pretend
  that a terminal print is an SMS. To enable real SMS, connect an SMS provider account,
  configure API credentials and Indian DLT-approved sender/template details.
- Localhost is accessible only on this computer. For patient phones to access it,
  deploy it to a secure public HTTPS server.
- Change SECRET_KEY and ADMIN_PIN before public deployment.
- This is a demo, not a production hospital system. Add stronger authentication,
  HTTPS, backups, privacy controls and audit review before real patient use.
