@echo off
set "SONAR_WEB_HOST=127.0.0.1"
for /d %%J in ("%USERPROFILE%\tools\jdk*") do set "SONAR_JAVA_PATH=%%J\bin\java.exe"
for /d %%S in ("%USERPROFILE%\tools\sonarqube*") do start "SonarQube" "%%S\bin\windows-x86-64\StartSonar.bat"
echo SonarQube aciliyor, yaklasik 1 dakika surer.
timeout /t 60
start http://127.0.0.1:9000/dashboard?id=rl-test-uretici
