export { useStore as useValue } from "@nanostores/react";
export const Button = "button",
  Tip = "span",
  Codicon = () => null,
  GlyphSpinner = () => null;
export const host = {
  onEvent: () => () => {},
  requestProfile: (_, method, params) => window.rpc(method, params),
};
export const resolveSiblingWsUrl = (_, path) => "ws://" + location.host + path;
export const onBrowserZoomSettled = () => () => {};
export const EmptyState = ({ title }) => <div>{title}</div>;
export const ScreenNotInstalled = () => <div>missing dependencies</div>;
export const useBots = () => ({
  screen: new Proxy({}, { get: (_, key) => key }),
});
export const botSelectionKey = (b) => b.name;
export const retainRouteSocket = async () => () => {};
export const resolveBotConnectionRoute = () => ({ status: "not_scoped" });
