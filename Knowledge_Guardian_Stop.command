#!/usr/bin/env bash
# Зупинити демонстрацію, запущену файлами Knowledge_Guardian_*.command. Подвійний клік у Finder.
exec "$(cd "$(dirname "$0")" && pwd)/demo/launch_defence.sh" stop
