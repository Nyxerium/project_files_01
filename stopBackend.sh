#!/bin/bash
# Stoppt das Smart Ticket Helper Backend
PID_FILE=/srv/smart_ticket_helper/.backend.pid
if [ -f "$PID_FILE" ]; then
    kill $(cat "$PID_FILE") && rm "$PID_FILE"
    echo "Backend gestoppt."
else
    echo "Kein laufendes Backend gefunden."
fi
