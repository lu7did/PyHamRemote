@Rem #!/usr/bin/env python3
@Rem #*--------------------------------------------------------------------------------------
@Rem #* dx_proxy
@Rem #* Program to filter a cluster telnet stream and repost spots for a given callsign
@Rem #* reformatted as from a local cluster
@Set MyPATH="H:\Mi unidad\MyGoogle\Personal\Contest\PyHamRemote\dx_proxy"
@Cd %MyPATH%
@Rem python dx_proxy.py -R telnet.reversebeacon.net -P 7000 -k "LU2EIC" -r LU2EIC -L 9000 -f LT7D
python dx_proxy.py -R lu9da.no-ip.org -P 7300 -k "LT7D" -r "LT7D" -L 9000 -f "LT7D"

