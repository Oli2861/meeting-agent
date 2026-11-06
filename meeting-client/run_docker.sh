#!/bin/bash
docker build -t meeting-bot .
docker run --rm --init --ipc=host \
  -v "$PWD/out:/app/out" \
  meeting-bot "https://teams.microsoft.com/meet/325743909285025?p=Fpx2ml7apOvzN8qVe9" 60
