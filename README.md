
## Components Description
- cdci.exe : 
  - A Windows CLI exe for CDCIAPI.dll in `cdci_console` folder
  - Depends on CDCIAPI.dll, whose source code is in `cdciapi` folder

- CDCIAPI.dll :
  - A C++ library for MPC04 and YMPC01 USB device
  - Source code is in `cdciapi` folder
  - Communicate with MPC04 through Windows Driver

- MPC04-Win-Driver :
  - Windows driver for MPC04 and YMPC01 device

- YMPC01 :
  - Source code is in `ympc_firmware` folder.
  - a USB device simulates MPC04 device and reuse MPC04's Window Driver
  - Controlled by CDCIAPI.all through MPC04-Win-Driver

## Control Flow
`cdci.exe` -> `CDCIAPI.dll` -> `MPC04-Win-Driver` -> `YMPC01 Device`

## Folder Function Description
- cdci_console : Folder for cdci.exe
- cdciapi : Source code folder for CDCIAPI.all
- MPC04_Win_Drivers : Folder for MPC04 Windows Driver
- ympc_firmware : Folder for YMPC01 source code