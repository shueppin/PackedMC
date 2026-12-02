@echo off
cls
setlocal


set "pythonExecutable=%~1"
set "requirementsPath=%~2"
set "pythonLibraries=%~3"



:: Different colors:
:: - ca = answer color, used for the user's answers to the questions
:: - ce = error color, used for all errors
:: - cf = used for the list of libraries
:: - ci = information color, used for all the information of other scripts (like the python output)
:: - cm = main color, used for most information
:: - cq = question color, used for questions which the user needs to answer
:: - cr = reset color, used to reset all color codes
set "ca=[37m"
set "ce=[31m"
set "cf=[33m"
set "ci=[90m"
set "cm=[36m"
set "cq=[96m"
set "cr=[0m"


:: Display information what happens now
title PackedMC Requirements Updater
echo.
echo %cm%This is the PackedMC Requirements Updater.
echo.
echo It will install or update the following python packages via PIP: %cf%
echo.
echo %pythonLibraries%
echo.
echo.

:: Ask the user if he wants to continue with the download
set /p userPermission=%cq%Do you want to continue with the download? (YES/no): %ca%
if /I "%userPermission%"=="y" goto UserPermission
if /I "%userPermission%"=="yes" goto UserPermission
if /I "%userPermission%"=="n" goto noUserPermission
if /I "%userPermission%"=="no" goto noUserPermission


:UserPermission

:: Start the download of the requirements
echo.
echo %cm%Starting the download of the requirements... %ci%
echo.

%pythonExecutable% -m pip install -r "%requirementsPath%"

echo.
echo %cm%Finished the download / update of the requirements.
echo You can now start PackedMC again. This script will close soon. %cr%
timeout /t 10
exit


:noUserPermission

echo.
echo %ce%The download of the requirements has been canceled by the user. %cr%
echo.
pause
