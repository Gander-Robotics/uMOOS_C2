# Connect other devices and take control

uMOOS_C2 is a web server on the shoreside machine. Any device that can
reach that machine over the network opens the same page in a browser:
another laptop, a tablet on the boat, a phone, or a computer on a VPN.
Nothing is installed on those devices.

## Connect

1. Put the device on the same network as the shoreside machine: the same
   Wi-Fi or LAN, a hotspot the shoreside machine hosts (below), or a VPN.
2. Find the shoreside address. Any of these works:
   - the uMOOS_C2 appcast, which prints the operator URL;
   - the `?` panel in the page on the shoreside machine, which shows the
     URL and a QR code;
   - the MOOS variable `UMC2_URL`;
   - `ipconfig getifaddr en0` on macOS, `hostname -I` on Linux.
3. Open `http://<address>:8800` on the device (the port is `web_port`).

The device starts as an **observer**. It sees everything live but cannot
post until it takes control.

### Firewall

- **macOS** asks once whether Python may accept incoming connections.
  Allow it. If the prompt was dismissed, allow Python under System
  Settings > Network > Firewall > Options.
- **Linux** with ufw enabled: `sudo ufw allow 8800/tcp`.

### Server settings

```
web_bind = 0.0.0.0     // all interfaces (default); 127.0.0.1 keeps it on this machine
web_port = 8800
frame_rate = 10        // updates per second to each browser; lower it for a weak link
```

Each browser gets its own update stream. A slow or sleeping device drops
frames and catches up with a full snapshot; it never slows the MOOS side.
Appcasts and realmcasts are requested only while some browser is viewing
them.

Maps work without internet on the devices: the shoreside server fetches
and caches the tiles, so the devices only need to reach the shoreside
(see [install.md](install.md#offline-maps)).

## Host a hotspot from the shoreside laptop

With no Wi-Fi in the field, the shoreside laptop can be the access point.
On Ubuntu with NetworkManager, a USB Wi-Fi adapter is the easiest
choice, because the built-in Wi-Fi stays free for another network.

```
nmcli device                                            # find the adapter, e.g. wlx...
nmcli device wifi hotspot ifname <adapter> con-name Hotspot ssid <name> password <password>
nmcli connection modify Hotspot connection.autoconnect yes ipv4.method shared ipv4.addresses 10.42.0.1/24
nmcli connection up Hotspot
```

The laptop is then always `10.42.0.1` on that network and hands out
addresses to the devices that join. Devices open `http://10.42.0.1:8800`.
With `autoconnect yes` the hotspot comes back after a reboot.

## Take control

Two roles:

| Role | Can |
|---|---|
| **Observer** | See the map, vehicles and shapes live; browse appcasts and realmcasts; add scope variables; open graphs; move its own view |
| **Operator** | Everything an observer can, plus every action that posts: buttons, contexts, dash controls, plugins, the command folio, uPokeDB, clearing |

Browsers on the shoreside machine are operators without a password.
Other devices take control in either of two ways:

- **Password.** Tap the role badge in the top bar and enter the operator
  password.
- **Operator URL.** Open the URL with `?token=<password>`, shown in the
  appcast and under `?` with a QR code. Scanning the QR code with a tablet
  opens the page already in control.

Tapping the badge as an operator locks the device back to observer. Do
this before pocketing a phone or handing a tablet over. More than one
device can be an operator at once.

### Settings

```
operator_password = <string>      // default takecontrol!
allow_remote_operators = true     // false: only browsers on the shoreside machine can post
local_operator = host             // which browsers are operators without a password
```

| `local_operator` | Operator without a password |
|---|---|
| `host` (default) | browsers on the shoreside machine, by any of its addresses |
| `loopback` | only browsers on the shoreside machine that use `localhost` / `127.0.0.1` |
| `none` | nobody; every browser enters the password |

The appcast notes when the default password is in use. Change it for
anything beyond a bench test. The example missions take `--password=` or
`UMC2_PASSWORD`.

### Accountability

Every post carries `umc2=<client>` in its source-aux, so the MOOS log
records which device made it. The Log panel lists connected clients,
their roles, and every post, unlock and refused attempt, including wrong
passwords.

### Security

The password stops stray taps and casual access on a trusted network; it
is not a security boundary. The server is plain HTTP, so the password and
every command cross the network unencrypted. For anything beyond the
field network:

- use a VPN, or
- use an SSH tunnel: `ssh -L 8800:localhost:8800 user@shoreside`, then
  open `http://localhost:8800`. A tunneled browser arrives from the
  shoreside machine itself, so it is an operator without a password; the
  SSH login is the authentication.

Do not expose the port to the internet.

## Phones and tablets

A device whose main pointer is a finger gets a touch layout. It counts
as a phone when its shortest screen side is under 600 px, and a tablet
otherwise. `?layout=phone`, `tablet` or `desktop` in the URL forces a
layout on that device (remembered); `?layout=auto` goes back to detection.

- **One docked panel at a time**, so the map keeps the rest of the
  screen: along the bottom in portrait, on the right in landscape. It
  moves when the device rotates. A tab strip switches between Infocast,
  uDashFast, uGraphViz, Survey, Cmd, Scope, Layers and Log, and a grip
  resizes the dock. The infocast and the dashboards replace each other.
- **Scroll without touching a control.** In the docked panel, a strip
  along each edge has no controls, so a thumb can scroll the widgets
  there.
- **Sliders and dials resist accidental changes.** A slider moves only
  on a sideways drag, by the distance dragged; it does not jump to the
  finger, and a tap or a vertical swipe does nothing to it. A dial turns
  only when the drag starts on its knob.
- **Map.** A long press does what a right click does; the context menu
  opens as a sheet at the bottom. Drawn contexts get a floating Post /
  Cancel bar. Pinch zooms.
- **Buttons** are behind the menu button in the top bar. The bottom line
  shows the active vehicle; tap it for the inspector.
- **Me** needs the device's location, which browsers give only to https
  pages. Over plain HTTP, set `device_position_var` to a MOOS variable
  with the shoreside position instead.
