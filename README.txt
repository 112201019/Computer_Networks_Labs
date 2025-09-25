=========================================================
Lab Assignment-3: Network Programming / UDP
=========================================================

Team Members:
-------------
*   Partner A: Venkat Rohith Juturu, Roll No: 112201018
*   Partner B: Sriram Nangunoori, Roll No: 112201019


Assignment Roles:
-----------------
*   Partner A (Thread-based Client, Non-thread-based Server)
*   Partner B (Non-thread-based Client, Thread-based Server)

## Execution

All commands should be run from the top-level project directory (`Sriram-RohithLab-3/`). The necessary `client` and `server` wrapper scripts are included and have been made executable.

*   Before running these you might need to have executable permissions on the files for that follow the following commands
    `chmod +x A/client/client`
    `chmod +x A/server/server`
    `chmod +x B/client/client`
    `chmod +x B/server/server`

### To Run a Server:

*   **Thread-based Server:**
    `./B/server/server <port>`

*   **Not thread-based Server:**
    `./A/server/server <port>`


### To Run a Client:

*   **Thread-based Client:**
    `./A/client/client <host> <port>`

*   **Not thread-based Client:**
    `./B/client/client <host> <port>`