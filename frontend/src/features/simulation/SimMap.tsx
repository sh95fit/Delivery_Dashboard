import { useEffect, useRef, useState } from "react";
import ErrorBox from "@/components/ui/ErrorBox";
import { loadNaverMaps } from "@/features/map/MapSection";
import type { SimPoint } from "@/api/simulation";

/* [P9-2b] 시뮬레이션 지도 — 기존 배송지 = 노선 색 점(고정 픽셀 · 누르면 정보창 · 강조 노선 외는 흐리게) · 신규 = 번호 핀
 * 선택 신규 = 1km·2km 고리 + 1km 안 배송지 테두리 + 강조 노선 최근접 배송지 안내선 · 조정안 = 고리(빨강 옮기기 · 주황 순서) + 받는 노선 점선 */
export type MapCand = { id: string; no: number; name: string; lat: number; lng: number; sel: boolean };
export type MapLink = { lat: number; lng: number; toMid: number | null; kind: "move" | "reorder" };
export const ptKey = (p: { lat: number; lng: number; mid: number }) => `${p.lat},${p.lng},${p.mid}`;

type Props = {
  points: SimPoint[];
  color: (mid: number) => string;
  names: (mid: number) => string;
  focus: number[] | null;
  near: Set<string>;
  cands: MapCand[];
  links: MapLink[];
  guide: [number, number, number, number] | null;
  guideColor: string;
  origin: [number, number] | null;
  onPick: (lat: number, lng: number) => void;
  onCand: (id: string) => void;
};

const CENTER = { lat: 37.5172, lng: 127.0473 };
const ESC: Record<string, string> = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
const esc = (s: string) => s.replace(/[&<>"']/g, (c) => ESC[c] ?? c);
const d2 = (aLat: number, aLng: number, bLat: number, bLng: number) => {
  const dy = aLat - bLat;
  const dx = (aLng - bLng) * Math.cos((aLat * Math.PI) / 180);
  return dx * dx + dy * dy;
};

export default function SimMap({ points, color, names, focus, near, cands, links, guide, guideColor, origin, onPick, onCand }: Props) {
  const el = useRef<HTMLDivElement | null>(null);
  const map = useRef<any>(null);
  const iw = useRef<any>(null);
  const pts = useRef<any[]>([]);
  const pins = useRef<any[]>([]);
  const rings = useRef<any[]>([]);
  const lines = useRef<any[]>([]);
  const lastSel = useRef<string | null>(null);
  const pickRef = useRef(onPick);
  const candRef = useRef(onCand);
  pickRef.current = onPick;
  candRef.current = onCand;
  const [ready, setReady] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    let dead = false;
    loadNaverMaps()
      .then(() => {
        if (dead || !el.current || map.current) return;
        const nv = (window as any).naver;
        map.current = new nv.maps.Map(el.current, { center: new nv.maps.LatLng(CENTER.lat, CENTER.lng), zoom: 12, scaleControl: true });
        iw.current = new nv.maps.InfoWindow({ content: "", borderWidth: 0, backgroundColor: "transparent", disableAnchor: true, pixelOffset: new nv.maps.Point(0, -6) });
        nv.maps.Event.addListener(map.current, "click", (e: any) => {
          iw.current?.close();
          pickRef.current(e.coord.lat(), e.coord.lng());
        });
        setReady(true);
      })
      .catch((e: unknown) => setErr(e instanceof Error ? e.message : String(e)));
    return () => {
      dead = true;
      iw.current?.close();
      for (const o of [...pts.current, ...pins.current, ...rings.current, ...lines.current]) o.setMap(null);
    };
  }, []);

  useEffect(() => {
    if (!ready) return;
    const nv = (window as any).naver;
    pts.current.forEach((o) => o.setMap(null));
    const on = focus && focus.length ? new Set(focus) : null;
    const out: any[] = [];
    for (const p of points) {
      const hi = !on || on.has(p.mid);
      const nr = near.has(ptKey(p));
      const big = Boolean(on && hi) || nr;
      const s = big ? 14 : 10;
      const cls = `sim-pt${big ? " on" : ""}${on && !hi ? " dim" : ""}${nr ? " near" : ""}`;
      const m = new nv.maps.Marker({
        map: map.current, position: new nv.maps.LatLng(p.lat, p.lng), zIndex: on && hi ? 30 : nr ? 20 : 10,
        icon: { content: `<div class="${cls}" style="background:${color(p.mid)}"></div>`, anchor: new nv.maps.Point(s / 2, s / 2) },
      });
      nv.maps.Event.addListener(m, "click", () => {
        iw.current.setContent(
          `<div class="iw"><div class="iw-head"><span class="iw-title">${esc(p.name ?? "배송지")}</span></div>`
          + `<div class="iw-sub"><span class="dot" style="background:${color(p.mid)}"></span>${esc(names(p.mid))} · 기준 기간 ${p.n}회 방문</div></div>`,
        );
        iw.current.open(map.current, m);
      });
      out.push(m);
    }
    if (origin) {
      out.push(new nv.maps.Marker({
        map: map.current, position: new nv.maps.LatLng(origin[0], origin[1]), zIndex: 50,
        icon: { content: '<div class="mk-origin">출발</div>', anchor: new nv.maps.Point(22, 31) },
      }));
    }
    pts.current = out;
  }, [ready, points, focus, near, color, names, origin]);

  useEffect(() => {
    if (!ready) return;
    const nv = (window as any).naver;
    pins.current.forEach((o) => o.setMap(null));
    pins.current = cands.map((c) => {
      const m = new nv.maps.Marker({
        map: map.current, position: new nv.maps.LatLng(c.lat, c.lng), zIndex: c.sel ? 200 : 100,
        icon: { content: `<div class="mk sim-cand${c.sel ? " sel" : ""}" title="${esc(c.name)}"><div class="mk-num">${c.no}</div></div>`, anchor: new nv.maps.Point(16, 16) },
      });
      nv.maps.Event.addListener(m, "click", () => candRef.current(c.id));
      return m;
    });
    const sel = cands.find((c) => c.sel);
    if (sel && sel.id !== lastSel.current) {
      const dy = 1300 / 111320;
      const dx = dy / Math.cos((sel.lat * Math.PI) / 180);
      map.current.fitBounds(new nv.maps.LatLngBounds(new nv.maps.LatLng(sel.lat - dy, sel.lng - dx), new nv.maps.LatLng(sel.lat + dy, sel.lng + dx)));
    }
    lastSel.current = sel ? sel.id : null;
  }, [ready, cands]);

  useEffect(() => {
    if (!ready) return;
    const nv = (window as any).naver;
    rings.current.forEach((o) => o.setMap(null));
    const out: any[] = [];
    const sel = cands.find((c) => c.sel);
    if (sel) {
      for (const [r, op] of [[1000, 0.05], [2000, 0]] as const) {
        out.push(new nv.maps.Circle({
          map: map.current, center: new nv.maps.LatLng(sel.lat, sel.lng), radius: r, strokeColor: "#111827", strokeOpacity: 0.7,
          strokeWeight: 1.5, strokeStyle: "shortdash", fillColor: "#111827", fillOpacity: op, clickable: false,
        }));
      }
    }
    if (guide) {
      out.push(new nv.maps.Polyline({
        map: map.current, path: [new nv.maps.LatLng(guide[0], guide[1]), new nv.maps.LatLng(guide[2], guide[3])],
        strokeColor: guideColor, strokeWeight: 3, strokeStyle: "shortdash", clickable: false,
      }));
    }
    rings.current = out;
  }, [ready, cands, guide, guideColor]);

  useEffect(() => {
    if (!ready) return;
    const nv = (window as any).naver;
    lines.current.forEach((o) => o.setMap(null));
    const out: any[] = [];
    for (const l of links) {
      const c = l.kind === "move" ? "#dc2626" : "#d97706";
      out.push(new nv.maps.Circle({
        map: map.current, center: new nv.maps.LatLng(l.lat, l.lng), radius: 120, fillOpacity: 0, strokeColor: c, strokeWeight: 3, clickable: false,
      }));
      if (l.toMid == null) continue;
      let best: SimPoint | null = null;
      let bd = Infinity;
      for (const p of points) {
        if (p.mid !== l.toMid) continue;
        const d = d2(l.lat, l.lng, p.lat, p.lng);
        if (d < bd) { bd = d; best = p; }
      }
      if (best) {
        out.push(new nv.maps.Polyline({
          map: map.current, path: [new nv.maps.LatLng(l.lat, l.lng), new nv.maps.LatLng(best.lat, best.lng)],
          strokeColor: c, strokeWeight: 3, strokeStyle: "shortdash", clickable: false,
        }));
      }
    }
    lines.current = out;
  }, [ready, links, points]);

  return (
    <>
      <div ref={el} className="map-canvas" />
      {err && <div className="sim-map-err"><ErrorBox message={err} /></div>}
    </>
  );
}
