' Recykal Social Listening - auto-start at Windows sign-in (hidden, no console window).
' Runs autostart\watchdog.py, which keeps poller.py + dashboard.py (port 8660) alive
' and relaunches either if it stops.
' This is the TEMPLATE. The ACTIVE copy lives in your Startup folder:
'   %APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\SocialListening.vbs
' Delete it there (or run autostart\uninstall.ps1) to turn auto-start off.
' Logs: recykal-linkedin-mentions\logs\
Dim shell
Set shell = CreateObject("WScript.Shell")

' Free port 8660 first (avoid "address in use" if an old copy is still running)
shell.Run "cmd /c for /f ""tokens=5"" %a in ('netstat -aon ^| find "":8660"" ^| find ""LISTENING""') do taskkill /PID %a /F", 0, True
WScript.Sleep 1000

shell.CurrentDirectory = "C:\Users\yogendra.majjari\recykal-linkedin-mentions"
shell.Run """C:\Users\yogendra.majjari\AppData\Local\Python\pythoncore-3.14-64\pythonw.exe"" ""C:\Users\yogendra.majjari\recykal-linkedin-mentions\autostart\watchdog.py""", 0, False
