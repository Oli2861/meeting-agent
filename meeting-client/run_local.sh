#!/bin/bash
# read -p "Enter teams meeting url" url
npm install && npx playwright install chromium && node src/join.ts https://teams.microsoft.com/meet/325743909285025?p=Fpx2ml7apOvzN8qVe9 120
