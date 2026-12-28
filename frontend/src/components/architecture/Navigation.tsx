import { MiniMap, Panel, useReactFlow, useViewport } from "@xyflow/react";
import { useState } from "react";
import { CARD_WIDTH, CARD_HEIGHT } from "./visualLayout";

export function Navigation({selected, count}: {selected?: string; count: number}) {
  const flow = useReactFlow();
  const {zoom} = useViewport();
  const [map, setMap] = useState(count >= 15);
  function pan(horizontal: number, vertical: number) {
    const viewport = flow.getViewport();
    void flow.setViewport({...viewport, x: viewport.x + horizontal, y: viewport.y + vertical});
  }
  function center() {
    const node = selected && flow.getNode(selected);
    if (node) void flow.setCenter(node.position.x + CARD_WIDTH / 2, node.position.y + CARD_HEIGHT / 2, {zoom:Math.max(1,zoom)});
  }
  return <>
    <Panel position="bottom-left" className="map-navigation">
      <button aria-label="Zoom out" onClick={() => flow.zoomOut()}>−</button>
      <button aria-label="Reset zoom to 100%" onClick={() => flow.zoomTo(1)}>{Math.round(zoom * 100)}%</button>
      <button aria-label="Zoom in" onClick={() => flow.zoomIn()}>+</button>
      <button onClick={() => flow.fitView({padding:0.16})}>Fit view</button>
      <button onClick={center} disabled={!selected}>Center selected</button>
      <button aria-pressed={map} onClick={() => setMap(!map)}>Minimap</button>
      <button aria-label="Pan left" onClick={() => pan(80,0)}>←</button>
      <button aria-label="Pan right" onClick={() => pan(-80,0)}>→</button>
      <button aria-label="Pan up" onClick={() => pan(0,80)}>↑</button>
      <button aria-label="Pan down" onClick={() => pan(0,-80)}>↓</button>
    </Panel>
    {map && <MiniMap pannable zoomable onClick={(_, point) => { void flow.setCenter(point.x, point.y, {zoom}); }} position="top-right" nodeColor="#e79062"
      maskColor="rgba(0,0,0,.56)" style={{width:144,height:96}} />}
  </>;
}
