# Example: a forced-recirculation evaporator

A complete project built from nothing by a script, through the operations of OpenPnID — the same door the dashboard and an AI
assistant use. It concentrates a sugar solution from 15 % to 60 % in a single-effect evaporator under vacuum.

```
python3 examples/evaporator/build_evaporator.py ~/projects/examples      # makes ~/projects/examples/evaporator (15P-EVAP)
cd ~/projects/examples/evaporator && openpnid web                        # open it in the dashboard
```

| Step | What the script writes |
|---|---|
| BFD | cell 20 *Evaporation*: unit 20010 *Evaporator*, unit 20020 *Condensation and vacuum*; battery limits for the solution, the concentrate, the condensate, the vent, steam and cooling water; the streams between them |
| PFD | the feed tank with its pump, motor, outlet valve, flow transmitter and flow valve; the evaporator — steam heater, vapour separator, recirculation pump, concentrate pump, steam valve and trap, extraction valve, check valve; the condenser, the condensate receiver, the liquid ring vacuum pump with its air bleed valve, the condensate pump. Level, pressure and temperature transmitters mounted on their nozzles. Four loops: feed flow, separator temperature (steam valve), separator level (extraction valve), vacuum (air bleed) |
| Balance | one case *Nominal*, water and sucrose: 2 000 kg/h of feed at 15 %, 500 kg/h of concentrate at 60 %, about 1 500 kg/h of vapour; steam and cooling water used |
| Control | three plant states (stopped, production, cleaning in place), setpoints of the loops and pumps, the alarms of the levels, the separator temperature and the vacuum, two interlocks (the recirculation pump and the feed pump stop on very low level) |
| Piping | two pipe classes (stainless steel for the process and the cooling water, carbon steel for steam), 18 lines nozzle to nozzle with their in-line objects, DN, design pressure and temperature |
| Signals | seven transmitters on analogue inputs of the PLC, five motors on the motor control centre |
| Documents | the P&ID on two sheets (feed and evaporator; condensation and vacuum) with the legend and the line list, the equipment, line, I/O, motor, nozzle, stream and utility lists, the datasheets and a request for quotation for every apparatus |
| Review | the review of the design with two decisions of the engineer: no strainer before the recirculation pump (accepted: cleaned in place), the steam trap station (confirmed) |

The values are an illustration, not a design: an engineer sizes a real plant. The Check of the project has no error; its warnings
say what is still open (setpoints of the other states, alarms not decided, objects without an interlock) — the work that is left,
as on a real project. The P&ID is placed by the program; arrange the sheets in draw.io and the next Generate keeps your layout.

The script runs with every version of OpenPnID in the tests (`tests/test_example_evaporator.py`). Licence: as OpenPnID.
