@echo off
for /r ".git\refs" %%F in (desktop.ini) do if exist "%%F" (
    echo Removing "%%F"
    attrib -h -s -r "%%F"
    del /f /q "%%F"
)
git pull

