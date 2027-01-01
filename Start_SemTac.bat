@echo off
title SemTac - Personal Academic Management
cd /d "D:\SemTac"
"D:\SemTac\.venv\Scripts\python.exe" -m streamlit run "D:\SemTac\main.py" --server.address 127.0.0.1
pause
