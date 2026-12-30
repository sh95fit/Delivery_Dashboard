import { useEffect, useRef, useState } from "react";
import ErrorBox from "@/components/ui/ErrorBox";
import { loadNaverMaps } from "@/features/map/MapSection";
import type { SimPoint } from "@/api/simulation";

/* [P9-2] 시뮬레이션 지도 — 기존 배송지 = 노선 색 점 (focus 노선만 진하게) · 신규 = 번호 핀 · 조정안 = 고리(빨강 옮기기 · 주황 순서) + 받는 노선 점선 */
export type MapCand = { id: string; no: number; name: string; lat: number; lng: number; sel: boolean };
export type MapLink = { lat: number; lng: number; toMid: number | null; kind: "move" | "reorder" };

type Props = {
  points: SimPoint[];
  color: (mid: number) => string;
  focus: number[] | null;
  cands: MapCand[];
  links: MapLink[];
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

export default function SimMap({ points, color, focus, cands, links, origin, onPick, onCand }: Props) {
  const el = useRef<HTMLDivElement | null>(null);
  const map = useRef<any>(null);
  const pts = useRef<any[]>([]);
  const pins = useRef<any[]>([]);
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
        nv.maps.Event.addListener(map.current, "click", (e: any) => pickRef.current(e.coord.lat(), e.coord.lng()));
        setReady(true);
      })
      .catch((e: unknown) => setErr(e instanceof Error ? e.message : String(e)));
    return () => {
      dead = true;
      for (const o of [...pts.current, ...pins.current, ...lines.current]) o.setMap(null);
    };
  }, []);

  useEffect(() => {
    if (!ready) return;
    const nv = (window as any).naver;
    pts.current.forEach((o) => o.setMap(null));
    const on = focus && focus.length ? new Set(focus) : null;
    const arr = on ? [...points].sort((a, b) => Number(on.has(a.mid)) - Number(on.has(b.mid))) : points;
    const out: any[] = [];
    for (const p of arr) {
      const hi = !on || on.has(p.mid);
      out.push(new nv.maps.Circle({
        map: map.current, center: new nv.maps.LatLng(p.lat, p.lng), radius: on && hi ? 60 : 40,
        fillColor: color(p.mid), fillOpacity: hi ? 0.7 : 0.08, strokeColor: "#ffffff", strokeWeight: on && hi ? 1 : 0, clickable: false,
      }));
    }
    if (origin) {
      out.push(new nv.maps.Marker({
        map: map.current, position: new nv.maps.LatLng(origin[0], origin[1]), zIndex: 50,
        icon: { content: '<div style="padding:2px 6px;border-radius:4px;background:#111827;color:#fff;font-size:11px">출발</div>', anchor: new nv.maps.Point(16, 10) },
      }));
    }
    pts.current = out;
  }, [ready, points, focus, color, origin]);

  useEffect(() => {
    if (!ready) return;
    const nv = (window as any).naver;
    pins.current.forEach((o) => o.setMap(null));
    pins.current = cands.map((c) => {
      const s = c.sel ? 30 : 24;
      const bg = c.sel ? "#111827" : "#ffffff";
      const fg = c.sel ? "#ffffff" : "#111827";
      const m = new nv.maps.Marker({
        map: map.current, position: new nv.maps.LatLng(c.lat, c.lng), zIndex: c.sel ? 200 : 100,
        icon: {
          content: `<div title="${esc(c.name)}" style="width:${s}px;height:${s}px;border-radius:50%;background:${bg};color:${fg};border:2px solid #111827;display:flex;align-items:center;justify-content:center;font:700 12px sans-serif;box-shadow:0 1px 4px rgba(0,0,0,.4);cursor:pointer">${c.no}</div>`,
          anchor: new nv.maps.Point(s / 2, s / 2),
        },
      });
      nv.maps.Event.addListener(m, "click", () => candRef.current(c.id));
      return m;
    });
    const sel = cands.find((c) => c.sel);
    if (sel && sel.id !== lastSel.current) map.current.panTo(new nv.maps.LatLng(sel.lat, sel.lng));
    lastSel.current = sel ? sel.id : null;
  }, [ready, cands]);

  useEffect(() => {
    if (!ready) return;
    const nv = (window as any).naver;
    lines.current.forEach((o) => o.setMap(null));
    const out: any[] = [];
    for (const l of links) {
      const c = l.kind === "move" ? "#dc2626" : "#d97706";
      out.push(new nv.maps.Circle({
        map: map.current, center: new nv.maps.LatLng(l.lat, l.lng), radius: 120,
        fillOpacity: 0, strokeColor: c, strokeWeight: 3, clickable: false,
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
    <div>
      {err && <ErrorBox message={err} />}
      <div ref={el} style={{ width: "100%", height: 600, borderRadius: 8, background: "#f3f4f6" }} />
    </div>
  );
}
