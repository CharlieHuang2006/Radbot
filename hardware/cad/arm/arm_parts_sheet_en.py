# SPDX-License-Identifier: MIT
# English-label variant of arm_parts_sheet.py for the public README (labels only; geometry and projection unchanged).
"""Arm part sheet, English labels. Usage: python arm_parts_sheet_en.py <group-STL dir> <out.png>"""
import sys, numpy as np
D, OUT = sys.argv[1:3]; sys.argv = ["x"]
from stl_render import load
from PIL import Image, ImageDraw, ImageFont
def _font(size):
    """Hiragino (macOS) first, then common open fonts; set RADBOT_FONT to override."""
    import os
    for p in [os.environ.get("RADBOT_FONT", ""), "/System/Library/Fonts/Hiragino Sans GB.ttc",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/Library/Fonts/Arial Unicode.ttf"]:
        if p and os.path.exists(p): return ImageFont.truetype(p, size)
    return ImageFont.load_default()
P = [("adeck","01 ARM_DECK bridge plate","2h01 · 35 g","",(70,110,160),"on cradle rails, M2×4"),
     ("ybase","02 YAW_BASE yaw base","2h07 · 50 g","",(60,140,200),"yaw MG996R ① vertical"),
     ("ycap","03 YAW_CAP cap","1h19 · 29 g","",(90,160,120),"clamps 6806 outer ring"),
     ("shoulder","04 SHOULDER_R5 turntable","2h16 · 46 g","",(210,140,40),"shoulder MG996R ② + band post (30 above axis)"),
     ("upper","05 UPPER_R5 upper arm 120","2h08 · 38 g","",(70,120,190),"2 mm box walls, elbow MG90S ③, φ8 axle"),
     ("guard","06 ELBOW_GUARD gear cover","0h32 · 12 g","",(120,170,210),"covers 12T+24T, shares elbow screws M2×8"),
     ("pine","07 PINION_E 12T ×2","0h28 · 5 g","",(220,90,80),"horn pocket, centre M2×6; elbow + wrist"),
     ("g24","08 GEAR24 24T","0h35 · 8 g (incl. PINION_R5)","",(230,150,60),"m1.5, φ8 bore, 3×M2×8 to forearm"),
     ("pinr","08 PINION_R5 grip pinion","(printed with 24T)","",(220,120,170),"on grip 28BYJ-48 shaft"),
     ("fore","09 FORE_R5 forearm 70","1h17 · 22 g","",(90,170,80),"wrist MG90S ④ reversed, integral φ8 axle"),
     ("wrist","10 WRIST_R5 wrist + 18T","1h16 · 21 g","",(160,110,200),"wrist 1.5:1, flange carries roll stepper ⑤"),
     ("hand","11 HAND_R5 palm","1h31 · 31 g","",(60,160,150),"D-bore on roll shaft, grip stepper ⑥"),
     ("jaws","12 JAW_R5 wide jaw (×2)","0h44 · 9 g ×2","",(200,160,60),"tapered fingers, serrations + V-groove")]
TW, TH, C = 620, 470, 3
def view(tri, col, W=TW-20, H=TH-110, az=35, el=28):
    a, e = np.radians(az), np.radians(el)
    Rz = np.array([[np.cos(a),-np.sin(a),0],[np.sin(a),np.cos(a),0],[0,0,1]]); Rx = np.array([[1,0,0],[0,np.cos(e),-np.sin(e)],[0,np.sin(e),np.cos(e)]])
    Pp = (tri.reshape(-1,3) @ Rz.T @ Rx.T).reshape(-1,3,3); xy = Pp[:,:,[0,2]]; lo = xy.reshape(-1,2).min(0); hi = xy.reshape(-1,2).max(0)
    s = 0.88*min(W/(hi[0]-lo[0]+1e-9), H/(hi[1]-lo[1]+1e-9)); px = (xy-lo)*s; px[:,:,1] = H-px[:,:,1]
    px += [(W-(hi[0]-lo[0])*s)/2, -(H-(hi[1]-lo[1])*s)/2]
    n = np.cross(tri[:,1]-tri[:,0], tri[:,2]-tri[:,0]); n /= np.linalg.norm(n,axis=1)[:,None]+1e-12
    L = np.array([0.4,-0.5,0.75]); L /= np.linalg.norm(L); sh = 0.35+0.65*np.abs(n@L)
    zb = np.full((H,W), np.inf); img = np.full((H,W,3), 250, np.uint8); base = np.array(col, float)
    for i in range(len(Pp)):
        (x0,y0),(x1,y1),(x2,y2) = px[i]; d = Pp[i,:,1]
        xa,xb = int(max(min(x0,x1,x2),0)), int(min(max(x0,x1,x2),W-1)); ya,yb = int(max(min(y0,y1,y2),0)), int(min(max(y0,y1,y2),H-1))
        if xa>xb or ya>yb: continue
        det = (y1-y2)*(x0-x2)+(x2-x1)*(y0-y2)
        if abs(det)<1e-9: continue
        X,Y = np.meshgrid(np.arange(xa,xb+1)+.5, np.arange(ya,yb+1)+.5)
        l0 = ((y1-y2)*(X-x2)+(x2-x1)*(Y-y2))/det; l1 = ((y2-y0)*(X-x2)+(x0-x2)*(Y-y2))/det; l2 = 1-l0-l1
        m = (l0>=-1e-6)&(l1>=-1e-6)&(l2>=-1e-6)
        if not m.any(): continue
        z = l0*d[0]+l1*d[1]+l2*d[2]; sub = zb[ya:yb+1, xa:xb+1]; u = m&(z<sub); sub[u] = z[u]; img[ya:yb+1, xa:xb+1][u] = (base*sh[i]).astype(np.uint8)
    return Image.fromarray(img)
R = (len(P)+C-1)//C; im = Image.new("RGB", (C*TW, 110+R*TH), (240,240,240)); dr = ImageDraw.Draw(im)
f1, f2, ft = _font(26), _font(20), _font(34)
dr.text((24,20), "RadBot arm, design rev. r6.8 · part sheet (assembled orientation; total ≈ 17 h print, 314 g)", font=ft, fill=(30,30,30))
dr.text((24,66), "Size = bounding box L×W×H in mm (from STL). Print time and mass are slicer estimates, not weighed parts.", font=f2, fill=(100,100,100))
for k,(n,name,tg,st,col,note) in enumerate(P):
    t = load(f"{D}/{n}.stl"); dims = t.reshape(-1,3).max(0)-t.reshape(-1,3).min(0)
    x0, y0 = (k%C)*TW, 110+(k//C)*TH
    dr.rectangle([x0+8,y0+8,x0+TW-8,y0+TH-8], fill=(250,250,250), outline=(215,215,215))
    im.paste(view(t, col), (x0+10, y0+92))
    dr.text((x0+22,y0+16), name, font=f1, fill=col)
    dr.text((x0+22,y0+52), f"{dims[0]:.0f}×{dims[1]:.0f}×{dims[2]:.0f} mm · {tg}", font=f2, fill=(70,70,70))
    dr.text((x0+22,y0+TH-40), note, font=f2, fill=(90,90,90))
    if st:
        c = (60,150,80) if st=="printed" else (210,120,30); w = dr.textlength(st, font=f2)
        dr.rounded_rectangle([x0+TW-30-w-16,y0+18,x0+TW-30,y0+50], 8, fill=c); dr.text((x0+TW-38-w,y0+22), st, font=f2, fill=(255,255,255))
im.save(OUT)
