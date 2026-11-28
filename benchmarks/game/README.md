# Signal Run

Open `index.html` in a current desktop or mobile browser to play offline. Keep `game.js` in the same directory. Press **Start run**, then use WASD, the arrow keys, or the on-screen direction pad. Collect all eight gold signals. Purple blocks stop movement, and touching a red drone ends the run. Use **Restart** or **R** to start again.

The Canvas 2D renderer draws a perspective projection of the arena's 3D geometry. It culls back faces, sorts visible faces by depth, and draws animated signals and drones. The simulation caps elapsed time per update and subdivides movement into short steps to keep collisions consistent across frame rates.

With Node.js installed, run:

```sh
node --check game.js
node test_game.cjs
```

The test checks controls at the simulation level, collisions, pickups, win/loss, restart, timestep bounds, and perspective geometry. It also times 10,000 updates with 384 blocks, 128 signals, and 96 drones. The reported wall-clock time covers the simulation workload. Browser rendering is outside that measurement.
