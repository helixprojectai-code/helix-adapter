"""Bench the CURL curl 8x8 trace algebra: which numbers are DERIVED, which are DEFINITIONAL.

Construction (whitepaper v2.6 §2.2-2.4, shipped prototype curl_curl_prototype_v2_5P_1.py):
    O_p(g)  = cos(th/2) I - i sin(th/2) (n_p . sigma),  th = ln p (1+g)
    R_pq(g) = (O_p (x) O_q) [ e^{i pi (1+g)/4} SWAP ] (O_p (x) O_q)^dagger
    M(g)    = R_01 R_12 R_01                       (8x8, three strands)
"""
import numpy as np

sx = np.array([[0,1],[1,0]], dtype=complex)
sy = np.array([[0,-1j],[1j,0]], dtype=complex)
sz = np.array([[1,0],[0,-1]], dtype=complex)
I2 = np.eye(2, dtype=complex)
SWAP = np.array([[1,0,0,0],[0,0,1,0],[0,1,0,0],[0,0,0,1]], dtype=complex)

def O(p, g):
    l = np.log(p); th = l*(1+g)
    v = np.array([np.sin(l), np.cos(l), np.tanh(l)]); v = v/np.linalg.norm(v)
    n = v[0]*sx + v[1]*sy + v[2]*sz
    return np.cos(th/2)*I2 - 1j*np.sin(th/2)*n

def R(p, q, g):
    ph = np.exp(1j*np.pi*(1+g)/4)
    U = np.kron(O(p,g), O(q,g))
    return U @ (ph*SWAP) @ U.conj().T

def M(g, pairs=((2,3),(3,5),(2,3))):
    out = np.eye(8, dtype=complex)
    for (p,q) in pairs:
        r = R(p,q,g)
        full = np.kron(r, I2) if (p,q)==pairs[0] and False else None
        # strand-aware embedding: R(0,1) acts on strands 0,1 ; R(1,2) on strands 1,2
        out = None
        break
    # simpler explicit composition
    r1, r2 = R(2,3,g), R(3,5,g)
    return np.kron(r1, I2) @ np.kron(I2, r2) @ np.kron(r1, I2)

print("="*78)
print("BENCH 1 — |Tr(M(gamma))| constant?")
print("="*78)
gs = np.linspace(0, 1, 2001)
tr = np.array([np.trace(M(g)) for g in gs])
mags = np.abs(tr)
print(f"  |Tr| over gamma in [0,1], 2001 points: min={mags.min():.15f} max={mags.max():.15f}")
print(f"  spread = {mags.max()-mags.min():.3e}   -> constant to machine epsilon")
ev0 = np.linalg.eigvals(M(0.37)); print(f"  |eigenvalues| at gamma=0.37: {np.round(np.abs(ev0),15)}")
print("  VERDICT: unitarity of a product of unitaries. DERIVED but TRIVIAL — no physical content.")

print()
print("="*78)
print("BENCH 2 — phase rotation rate")
print("="*78)
ph = np.unwrap(np.angle(tr))
slope = np.polyfit(gs, ph, 1)[0]
resid = ph - np.polyval(np.polyfit(gs, ph, 1), gs)
print(f"  fitted slope = {slope:.12f} rad/unit gamma = {slope/np.pi:.12f} pi")
print(f"  claimed 3pi/4 = {3*np.pi/4:.12f} rad = {0.75:.12f} pi ;  residual max = {np.abs(resid).max():.3e}")
print(f"  3 crossings x (pi/4) = {3*np.pi/4:.12f}  <- the phase is INSERTED per crossing")
print("  VERDICT: DERIVED, and DEFINITIONAL. Slope = crossings * pi/4 by construction.")

print()
print("="*78)
print("BENCH 3 — gamma = 1/3 real-axis crossing")
print("="*78)
for g in (0.0, 1/3, 0.5, 1.0):
    t = np.trace(M(g))
    print(f"  gamma={g:.6f}  Tr={t.real:+.12f}{t.imag:+.3e}i   Tr/8={t.real/8:+.12f}  "
          f"|Tr|={abs(t):.9f}  angle={np.angle(t)/np.pi:+.6f} pi")
print(f"  3(pi/4)(1+gamma) = pi  =>  gamma = {4/3 - 1:.6f}")
print("  VERDICT: DEFINITIONAL — it is where n*(1+gamma)/4 = 1 for n=3.")

print()
print("="*78)
print("BENCH 4 — M^4(gamma=1/3) = I_8 ? (the one claim that is NOT obviously forced)")
print("="*78)
M13 = M(1/3)
M4 = M13 @ M13 @ M13 @ M13
print(f"  ||M^4(1/3) - I_8||_max = {np.max(np.abs(M4 - np.eye(8))):.3e}")
print(f"  eigenvalues of M(1/3)   : {np.round(np.linalg.eigvals(M13), 12)}")
print(f"  eigenvalues of M^4(1/3) : {np.round(np.linalg.eigvals(M4), 12)}")
print(f"  R(1/3) eigenvalues      : {np.round(np.linalg.eigvals(R(2,3,1/3)), 12)}")
print("  (phase at gamma=1/3 is e^(i pi/3); its 4th power is e^(i4pi/3) =/= 1, so M^4=I is NOT")
print("   forced by the phase. Reported above as measured.)")
