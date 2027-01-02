import type { PlateOptions } from './plateTemplates.ts'
import { plateSize } from './plateFit.ts'
import { cnGlyph, type CNRow } from './plateCNGlyphs.ts'

type Pen = CanvasRenderingContext2D
const standard: Partial<PlateOptions> = {
  layout: 'cn', face: 'regional', border: 'single', gap: 4, shadow: 1,
  ink: '#101114', trim: '#151413', fasteners: true, decoration: true,
}
const yellow = { ...standard, paper: '#FFC322', accent: '#FFD451' }
export const cnDefaults: Record<string, Partial<PlateOptions>> = {
  'cn-blue': { ...standard, paper: '#082586', ink: '#FEFEFC', trim: '#F6F9FC', accent: '#123BA2' },
  'cn-green': { ...standard, paper: '#1BCC58', accent: '#FAF9F6' },
  'cn-heavy': { ...standard, paper: '#1BC85A', accent: '#FFC436' },
  'cn-yellow': { ...yellow },
  'cn-yellow-double': { ...yellow },
}

// The plate compositor maps the design rectangle to the texture. Coordinates
// here follow GA 36-2018 figures 1, 6 and 7, with optical adjustments for ink.
const divider = 137
const dot = /^[·•・]$/u
const local = '"Microsoft YaHei UI","Yu Gothic UI",sans-serif'
const fonts: Record<PlateOptions['face'], string> = {
  regional: '700 100px ' + local,
  road: '650 100px Bahnschrift,"Arial Narrow",' + local,
  block: '900 100px "Arial Black",Impact,' + local,
  mono: '700 100px Consolas,"Courier New",' + local,
  slab: '700 100px Georgia,"Times New Roman",' + local,
  race: 'italic 800 100px Bahnschrift,"Arial Black",' + local
}

function box(x: number, y: number, w: number, h: number, radius: number) {
  const path = new Path2D()
  path.roundRect(x, y, w, h, radius)
  return path
}

// A repeatable stipple tile keeps the aluminium surface quiet at game size.
// Create it lazily so reading template metadata doesn't need a DOM.
let grain: HTMLCanvasElement | undefined
function stipple(p: Pen, w: number, h: number) {
  if (!grain) {
    grain = document.createElement('canvas')
    grain.width = grain.height = 128
    const g = grain.getContext('2d')!
    const tile = g.createImageData(128,128)
    let seed = 31
    for (let i=0; i<tile.data.length; i+=4) {
      seed = (Math.imul(1664525, seed) + 1013904223) >>> 0
      tile.data[i] = tile.data[i+1] = tile.data[i+2] = seed & 0x80000000 ? 255 : 0
      tile.data[i+3] = (seed >>> 28) * .72
    }
    g.putImageData(tile,0,0)
  }
  const pattern = p.createPattern(grain, 'repeat')
  if (!pattern) return
  pattern.setTransform({a:.55,d:.55})
  p.fillStyle = pattern
  p.fillRect(0,0,w,h)
}

function base(p: Pen, o: PlateOptions, w: number, h: number) {
  p.fillStyle = o.paper
  p.fillRect(0,0,w,h)
  if (!o.decoration) return
  if (o.template === 'cn-green') {
    const mint = p.createLinearGradient(0,0,0,h)
    mint.addColorStop(0,o.accent)
    mint.addColorStop(.16,o.accent)
    mint.addColorStop(.81,o.paper)
    mint.addColorStop(1,o.paper)
    p.fillStyle = mint
    p.fillRect(0,0,w,h)
  } else if (o.template === 'cn-heavy') {
    p.fillStyle = o.accent
    p.fillRect(0,0,divider,h)
  } else {
    const tint = p.createLinearGradient(0,0,w*.25,h)
    tint.addColorStop(0,o.accent)
    tint.addColorStop(1,o.paper)
    p.save()
    p.globalAlpha *= .27
    p.fillStyle = tint
    p.fillRect(0,0,w,h)
    p.restore()
  }
  const sheen = p.createLinearGradient(0,0,0,h)
  sheen.addColorStop(0,'#FFFFFF16')
  sheen.addColorStop(.23,'#FFFFFF00')
  sheen.addColorStop(.78,'#00000000')
  sheen.addColorStop(1,'#0000000C')
  p.fillStyle = sheen
  p.fillRect(0,0,w,h)
  stipple(p,w,h)
}

function fittings(p: Pen, o: PlateOptions, w: number, h: number) {
  if (o.border !== 'off') {
    const edge = o.border === 'cut'
      ? new Path2D(`M15 3H${w-3}V${h-15}L${w-15} ${h-3}H3V15Z`)
      : box(3,3,w-6,h-6,7)
    p.save()
    p.translate(0,.6)
    p.strokeStyle = '#040B2260'
    p.lineWidth = 3
    p.stroke(edge)
    p.translate(0,-1.2)
    p.strokeStyle = '#FFFFFF6A'
    p.stroke(edge)
    p.restore()
    p.strokeStyle = o.trim
    p.lineWidth = w === 480 ? 3.1 : 2.3
    p.stroke(edge)
    if (o.border === 'double') {
      p.lineWidth = 1.1
      p.stroke(box(6.5,6.5,w-13,h-13,4))
    }
  }
  if (!o.fasteners) return
  const halfPitch = h === 220 ? 127.5 : 112.5
  for (const x of [w/2-halfPitch,w/2+halfPitch]) {
    for (const y of [12.5,h-12.5]) {
      const slot = box(x-11.5,y-4,23,8,4)
      const inset = p.createLinearGradient(0,y-4,0,y+4)
      inset.addColorStop(0,'#827F74')
      inset.addColorStop(.18,'#DEE0DA')
      inset.addColorStop(.48,'#F6F7F2')
      inset.addColorStop(1,'#FFFFFF')
      p.strokeStyle = '#00000045'
      p.lineWidth = 1.1
      p.stroke(slot)
      p.fillStyle = inset
      p.fill(slot)
    }
  }
}

// A drawn colour wheel, E and plug for the new-energy separator. The symbol
// remains round even if the number is long or a proportional font is chosen.
function plug(p: Pen, x: number, y: number, scale: number) {
  p.save()
  p.translate(x,y)
  p.scale(scale,scale)
  const disk = new Path2D()
  disk.arc(0,0,13,0,Math.PI*2)
  const ring = p.createLinearGradient(-3,-13,3,13)
  ring.addColorStop(0,'#2786BF')
  ring.addColorStop(.35,'#127A5C')
  ring.addColorStop(1,'#418E38')
  p.fillStyle = ring
  p.fill(disk)
  p.clip(disk)
  for (const [i,c] of ['#2996D3','#EA6260','#F3C639','#7BB53C'].entries()) {
    p.fillStyle = c
    p.fillRect(-13,-9+i*4.8,13,4)
  }
  const head = new Path2D('M5 -10Q17 0 5 10H2V6H-5Q-8 6 -8 4.5Q-8 3 -5 3H2V-3H-5Q-8 -3 -8 -4.5Q-8 -6 -5 -6H2V-10Z')
  p.strokeStyle = '#10432C'
  p.lineWidth = 1.2
  p.stroke(head)
  p.fillStyle = '#FAFCF8'
  p.fill(head)
  p.restore()
}

// The paint callback treats outlines, pen strokes and local text identically
// so editors can still use the existing outline and shadow controls.
type Mark = (ink: string, expand: number) => void
function relief(p: Pen, o: PlateOptions, paint: Mark) {
  const outline = o.stroke * 1.6
  if (o.shadow) {
    p.save()
    p.translate(.4*o.shadow,.85*o.shadow)
    paint('#090A1670',outline+.9)
    p.restore()
    p.save()
    p.translate(-.32,-.65)
    paint('#FFFFFF80',outline+.55)
    p.restore()
  }
  if (outline) paint(o.strokeInk,outline)
  paint(o.ink,0)
}

function character(p: Pen, o: PlateOptions, ch: string, w: number, h: number, kind: CNRow) {
  if (!ch.trim()) return
  const glyph = o.face === 'regional' && cnGlyph(ch.toUpperCase(),kind)
  p.save()
  if (glyph) {
    p.scale(w/45,h/90)
    p.lineCap = 'square'
    p.lineJoin = 'miter'
    p.miterLimit = 2
    relief(p,o,(ink,expand) => {
      if (glyph.pen || expand) {
        p.strokeStyle = ink
        p.lineWidth = glyph.pen + expand
        p.stroke(glyph.path)
      }
      if (!glyph.pen) {
        p.fillStyle = ink
        p.fill(glyph.path,'evenodd')
      }
    })
  } else {
    p.font = fonts[o.face]
    p.textAlign = 'left'
    p.textBaseline = 'alphabetic'
    p.lineJoin = 'round'
    const m = p.measureText(ch)
    const gw = Math.max(1,m.actualBoundingBoxLeft+m.actualBoundingBoxRight)
    const gh = Math.max(1,m.actualBoundingBoxAscent+m.actualBoundingBoxDescent)
    const short = /^[-.,']/u.test(ch)
    const sx = Math.min(w/gw,h/gh)
    p.translate((w-gw*sx)/2,short ? h*.66 : h)
    p.scale(sx,short ? sx : h/gh)
    p.translate(m.actualBoundingBoxLeft,-m.actualBoundingBoxDescent)
    relief(p,o,(ink,expand) => {
      if (expand) {
        p.strokeStyle = ink
        p.lineWidth = expand
        p.strokeText(ch,0,0)
      }
      p.fillStyle = ink
      p.fillText(ch,0,0)
    })
  }
  p.restore()
}

function row(p: Pen, o: PlateOptions, value: string, kind: CNRow, centreX: number, centreY: number) {
  const upper = kind === 'upper', lower = kind === 'lower', nev = kind === 'ev'
  const size = o.size/100
  const height = upper ? 60 : lower ? 110 : 90
  const advance = upper ? 25 : lower ? 15 : nev ? 9 : 12
  const tracking = advance + (o.gap-4)*.85
  const cells = Array.from(value,ch => ({
    ch, width: dot.test(ch) ? (nev ? 31 : 10)
      : upper ? 80 : lower ? 65 : nev && /[a-z0-9]/i.test(ch) ? 43 : 45
  }))
  const total = cells.reduce((w,c) => w+c.width+tracking, -tracking)
  if (total <= 0) return
  const available = centreX*2-(upper ? 30 : lower ? 36 : 27)
  const dx = Math.min(size,available/total)
  const dy = Math.min(size,dx*1.6,upper ? 1.25 : lower ? 1.12 : 1.34)
  let x = centreX-total*dx/2
  for (const {ch,width} of cells) {
    if (dot.test(ch)) {
      const cx = x+width*dx/2
      if (nev && o.decoration) plug(p,cx,centreY,Math.min(dx,dy))
      else {
        const point = new Path2D()
        point.arc(cx,centreY,5*Math.min(dx,dy),0,Math.PI*2)
        relief(p,o,(ink,expand) => {
          if (expand) {
            p.strokeStyle = ink
            p.lineWidth = expand
            p.stroke(point)
          }
          p.fillStyle = ink
          p.fill(point)
        })
      }
    } else {
      p.save()
      p.translate(x,centreY-height*dy/2)
      character(p,o,ch,width*dx,height*dy,kind)
      p.restore()
    }
    x += (width+tracking)*dx
  }
}

export function drawCN(p: Pen, o: PlateOptions, photo: () => void, customLabels?: () => void): void {
  const double = o.template === 'cn-yellow-double'
  const nev = o.template === 'cn-green' || o.template === 'cn-heavy'
  const [w,h] = plateSize(o.template)
  p.save()
  p.clip(box(0,0,w,h,10))
  base(p,o,w,h)
  photo()
  fittings(p,o,w,h)
  if (customLabels) customLabels()
  else if (o.showNumber && o.number.trim()) {
    p.translate(o.tx*w/512,o.ty*h/256)
    // Missing punctuation in an ordinary registration shouldn't collapse
    // the series into the authority code. Keep custom strings editable.
    const number = o.number.replace(/^([\u4e00-\u9fff][a-z])(?=[a-z0-9]{5,6}$)/i,'$1·')
    if (double) {
      const first = number.slice(0,2)
      const rest = number.slice(2).replace(/^[·•・]/,'')
      row(p,o,first.length === 2 ? first[0]+'·'+first[1] : first,'upper',w/2,45)
      row(p,o,rest,'lower',w/2,145)
    } else row(p,o,number,nev ? 'ev' : 'single',w/2,70)
  }
  p.restore()
}
