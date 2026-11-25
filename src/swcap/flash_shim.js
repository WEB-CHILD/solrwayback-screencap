// Make old Flash-detection scripts believe a Flash player is installed.
//
// Many sites from the Flash era walked navigator.plugins looking for a plugin
// named "Shockwave Flash" and read a version number from its description.
// Without a match they served a "You need the latest Flash Player" page
// instead of the real one, so detection has to pass before anything useful
// can be captured. Shockwave (Director) is detected the same way.
//
// This only fools detection. Ruffle does the actual SWF rendering.
(() => {
  const mime = {
    type: "application/x-shockwave-flash",
    suffixes: "swf",
    description: "Shockwave Flash",
  };
  const make = (name, description) => {
    const plugin = { name, description, filename: "Flash Player.plugin", length: 1 };
    plugin[0] = mime;
    plugin.item = () => mime;
    plugin.namedItem = () => mime;
    return plugin;
  };
  // Version 6 satisfies most detection scripts of the period. Some reject
  // anything newer than the versions they knew about, so higher is not safer.
  const plugins = [
    make("Shockwave Flash", "Shockwave Flash 6.0 r29"),
    make("Shockwave for Director", "Shockwave 10.1"),
  ];
  plugins.item = (i) => plugins[i];
  plugins.namedItem = (n) => plugins.find((p) => p.name === n) || null;
  plugins.refresh = () => {};

  const mimeTypes = [mime];
  mimeTypes.item = (i) => mimeTypes[i];
  mimeTypes.namedItem = (n) => (n === mime.type ? mime : null);
  mimeTypes[mime.type] = mime;
  mime.enabledPlugin = plugins[0];

  Object.defineProperty(navigator, "plugins", { get: () => plugins, configurable: true });
  Object.defineProperty(navigator, "mimeTypes", { get: () => mimeTypes, configurable: true });
})();
