#!/bin/bash
# Startet das Smart Ticket Helper Backend (Port 8000)
cd /srv/smart_ticket_helper/backend
/srv/smart_ticket_helper/.venv/bin/uvicorn main:app --host 0.0.0.0 --port 8000 &
echo $! > /srv/smart_ticket_helper/.backend.pid
echo "Backend gestartet (PID $(cat /srv/smart_ticket_helper/.backend.pid)) — http://localhost:8000"
