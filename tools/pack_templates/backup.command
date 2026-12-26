#!/bin/bash
cd "$(dirname "$0")"
/usr/bin/env python3 backup.py --profile client
echo
read -n 1 -s -r -p "按任意键关闭窗口..."
echo
