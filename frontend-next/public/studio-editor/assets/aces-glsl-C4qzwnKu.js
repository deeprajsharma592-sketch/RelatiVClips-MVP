import{A as tt,b as F,c as z,D as q,d as B,X as ot,e as pt}from"./aces-B2X7IJzR.js";import{i as ct,r as U,g as nt}from"./camera-log-NXmj018k.js";const Tt=nt("rec709"),st=nt("bt2020"),dt=596046448e-16,R=65504,W=1e-10,m=Math.log10,St=.05,ut=.08,yt=.82,Ct=.03,wt=0,Et=135,Rt=.96,Xt=.93,Ht=.9811,Ot=48,I=.02;function et(c){const[t,s,n]=tt,o=1-c;return[[o*t+c,o*s,o*n],[o*t,o*s+c,o*n],[o*t,o*s,o*n+c]]}const at=et(Rt),rt=et(Xt);function Lt(c,t,s){return c<=2/3*s?t:c>=2*s?0:t*(s/c-.5)}function vt(c){const t=Math.max(1-Math.abs(c/2),0);return(1+Math.sign(c)*(1-t*t))/2}function Pt(c,t){const s=-t/2,n=t/2;let o=0;if(c>s&&c<n){const e=(c-s)*4/t,i=Math.trunc(e),a=e-i,l=a*a*a,_=a*a;i===3?o=l*(-1/6)+_*(3/6)+a*(-3/6)+1/6:i===2?o=l*(3/6)+_*(-6/6)+a*0+4/6:i===1?o=l*(-3/6)+_*(3/6)+a*(3/6)+1/6:i===0&&(o=l*(1/6))}return o*3/2}function $t(c,t,s){const n=Math.max(c,t,s),o=Math.min(c,t,s);return(Math.max(n,W)-Math.max(o,W))/Math.max(n,.01)}function Yt(c,t,s){const n=Math.sqrt(Math.max(s*(s-t)+t*(t-c)+c*(c-s),0));return(s+t+c+1.75*n)/3}function bt(c,t,s){if(c===t&&t===s)return Number.NaN;let n=180/Math.PI*Math.atan2(Math.sqrt(3)*(t-s),2*c-t-s);return n<0&&(n+=360),n}function Dt(c,t){const s=c-t;return s<-180?s+360:s>180?s-360:s}function it(c,t,s,n){const o=$t(c,t,s),e=Yt(c,t,s),i=vt((o-.4)/.2),a=1+Lt(e,St*i,ut);c*=a,t*=a,s*=a;const l=bt(c,t,s),_=Pt(Dt(l,wt),Et);c=c+_*o*(Ct-c)*(1-yt),c=Math.min(Math.max(c,0),R),t=Math.min(Math.max(t,0),R),s=Math.min(Math.max(s,0),R);const f=B;let r=f[0][0]*c+f[0][1]*t+f[0][2]*s,A=f[1][0]*c+f[1][1]*t+f[1][2]*s,p=f[2][0]*c+f[2][1]*t+f[2][2]*s;r=Math.min(Math.max(r,0),R),A=Math.min(Math.max(A,0),R),p=Math.min(Math.max(p,0),R);const h=at;n[0]=h[0][0]*r+h[0][1]*A+h[0][2]*p,n[1]=h[1][0]*r+h[1][1]*A+h[1][2]*p,n[2]=h[2][0]*r+h[2][1]*A+h[2][2]*p}function V(c,t,s,n){return(.5*c-t+.5*s)*n*n+(-c+t)*n+.5*c+.5*t}function u(c,t){const s=t.coefsLow.length-2,n=t.coefsHigh.length-2,o=m(Math.max(c,dt)),e=m(t.minX),i=m(t.midX),a=m(t.maxX);let l;if(o<=e)l=o*t.slopeLow+(m(t.minY)-t.slopeLow*e);else if(o<i){const _=(s-1)*(o-e)/(i-e),f=Math.trunc(_);l=V(t.coefsLow[f],t.coefsLow[f+1],t.coefsLow[f+2],_-f)}else if(o<a){const _=(n-1)*(o-i)/(a-i),f=Math.trunc(_);l=V(t.coefsHigh[f],t.coefsHigh[f+1],t.coefsHigh[f+2],_-f)}else l=o*t.slopeHigh+(m(t.maxY)-t.slopeHigh*a);return Math.pow(10,l)}function It(c,t){const s=t.coefsLow.length-2,n=t.coefsHigh.length-2,o=m(t.minX),e=m(t.midX),i=m(t.maxX),a=(e-o)/(s-1),l=(i-e)/(n-1),_=m(Math.max(c,1e-10)),f=(A,p,h,g)=>{const C=[];for(let d=0;d<p;d++)C.push((A[d]+A[d+1])/2);let S=0;for(let d=0;d<p-1;d++){if(_>C[d]&&_<=C[d+1]){S=d;break}if(d===0&&_===C[0]){S=0;break}}const X=A[S],x=A[S+1],H=A[S+2],O=.5*X-x+.5*H,y=-X+x,T=.5*X+.5*x-_,L=Math.sqrt(y*y-4*O*T),v=2*T/(-L-y);return h+(v+S)*g};let r;return _<=m(t.minY)?r=o:_<=m(t.midY)?r=f(t.coefsLow,s,o,a):_<m(t.maxY)?r=f(t.coefsHigh,n,e,l):r=i,Math.pow(10,r)}const b={coefsLow:[-4,-4,-3.1573765773,-.4852499958,1.8477324706,1.8477324706],coefsHigh:[-.7185482425,2.0810307172,3.6681241237,4,4,4],minX:.18*Math.pow(2,-15),minY:1e-4,midX:.18,maxX:.18*Math.pow(2,18),maxY:1e4,slopeLow:0,slopeHigh:0},N={coefsLow:[-1.6989700043,-1.6989700043,-1.4779,-1.2291,-.8648,-.448,.00518,.4511080334,.9113744414,.9113744414],coefsHigh:[.5154386965,.8470437783,1.1358,1.3802,1.5197,1.5985,1.6467,1.6746091357,1.687873339,1.687873339],minX:u(.18*Math.pow(2,-6.5),b),minY:.02,midX:u(.18,b),maxX:u(.18*Math.pow(2,6.5),b),maxY:48,slopeLow:0,slopeHigh:.04},lt=-6.5,ft=6.5,_t=-15,mt=18,Nt=.02,Zt=48,jt=1e-4,zt=1e4;function j(c,t){const[[s,n],[o,e]]=c;return t<=s?n:t>=o?e:n+(t-s)/(o-s)*(e-n)}function kt(c){return .18*Math.pow(2,j([[m(jt),_t],[m(Nt),lt]],m(c)))}function Gt(c){return .18*Math.pow(2,j([[m(Zt),ft],[m(zt),mt]],m(c)))}function J(c,t,s=0){const n={x:kt(c),y:c,slope:0},o={x:.18,y:4.8,slope:1.55},e={x:Gt(t),y:t,slope:0},i=(m(o.x)-m(n.x))/3,a=(h,g)=>h.slope*(m(h.x)+g)+(m(h.y)-h.slope*m(h.x)),l=[0,0,0,0,0];l[0]=a(n,-.5*i),l[1]=a(n,.5*i),l[3]=a(o,-.5*i),l[4]=a(o,.5*i);const _=j([[_t,.18],[lt,.35]],Math.log2(n.x/.18));l[2]=m(n.y)+_*(m(o.y)-m(n.y));const f=(m(e.x)-m(o.x))/3,r=[0,0,0,0,0];r[0]=a(o,-.5*f),r[1]=a(o,.5*f),r[3]=a(e,-.5*f),r[4]=a(e,.5*f);const A=j([[ft,.89],[mt,.9]],Math.log2(e.x/.18));r[2]=m(o.y)+A*(m(e.y)-m(o.y));const p=h=>Math.pow(2,Math.log2(h)-s);return{coefsLow:[l[0],l[1],l[2],l[3],l[4],l[4]],coefsHigh:[r[0],r[1],r[2],r[3],r[4],r[4]],minX:p(n.x),minY:n.y,midX:p(o.x),midY:o.y,maxX:p(e.x),maxY:e.y,slopeLow:n.slope,slopeHigh:e.slope}}function Ft(c,t,s){const n=J(c,s),o=Math.log2(It(t,n))-Math.log2(.18);return J(c,s,o)}const Y=1e-4,qt=15,D=1e3,Z=Ft(Y,qt,D);function Bt(c){const n=Math.pow(.08937034529451593,2.4),o=Math.pow((2.4-1)/.055,2.4-1)*Math.pow((1+.055)/2.4,2.4);return c>=n?(1+.055)*Math.pow(c,1/2.4)-.055:c*o}function Ut(c){return Math.pow(Math.max(c,0),1/2.4)}const Qt=.1593017578125,Wt=78.84375,Vt=.8359375,Jt=18.8515625,Kt=18.6875;function k(c){const t=Math.pow(Math.max(c,0)/1e4,Qt);return Math.pow((Vt+Jt*t)/(1+Kt*t),Wt)}const t0=.17883277,o0=.28466892,c0=.55991073;function n0(c,t,s,n){const o=.2627*c+.678*t+.0593*s,e=o===0?0:Math.pow(o/1e3,(1-1.2)/1.2),i=a=>{const l=o===0?0:e*(a/1e3);return l<=1/12?Math.sqrt(3*l):t0*Math.log(12*l-o0)+c0};n[0]=i(c),n[1]=i(t),n[2]=i(s)}const ht=ct(U(Tt)),Q=ct(U(st)),gt=U(st);function s0(c,t,s,n){const o=z,e=o[0][0]*c+o[0][1]*t+o[0][2]*s,i=o[1][0]*c+o[1][1]*t+o[1][2]*s,a=o[2][0]*c+o[2][1]*t+o[2][2]*s;let l=e+i+a;l===0&&(l=1e-10);const _=e/l,f=i/l,r=Math.pow(Math.min(Math.max(i,0),R),Ht),A=Math.max(f,1e-10),p=_*r/A,h=(1-_-f)*r/A,g=ot;n[0]=g[0][0]*p+g[0][1]*r+g[0][2]*h,n[1]=g[1][0]*p+g[1][1]*r+g[1][2]*h,n[2]=g[2][0]*p+g[2][1]*r+g[2][2]*h}const $=[0,0,0],w=[0,0,0];function e0(c,t,s,n,o){r0(c,t,s,o);const e=n==="srgb"?Bt:Ut;o[0]=e(o[0]),o[1]=e(o[1]),o[2]=e(o[2])}function a0(c,t,s,n){it(c,t,s,$);const o=u($[0],b),e=u($[1],b),i=u($[2],b),a=F,l=a[0][0]*o+a[0][1]*e+a[0][2]*i,_=a[1][0]*o+a[1][1]*e+a[1][2]*i,f=a[2][0]*o+a[2][1]*e+a[2][2]*i,r=B,A=r[0][0]*l+r[0][1]*_+r[0][2]*f,p=r[1][0]*l+r[1][1]*_+r[1][2]*f,h=r[2][0]*l+r[2][1]*_+r[2][2]*f,g=1/(Ot-I),C=(u(A,N)-I)*g,S=(u(p,N)-I)*g,X=(u(h,N)-I)*g;s0(C,S,X,w);const x=rt,H=x[0][0]*w[0]+x[0][1]*w[1]+x[0][2]*w[2],O=x[1][0]*w[0]+x[1][1]*w[1]+x[1][2]*w[2],y=x[2][0]*w[0]+x[2][1]*w[1]+x[2][2]*w[2],T=z;let L=T[0][0]*H+T[0][1]*O+T[0][2]*y,v=T[1][0]*H+T[1][1]*O+T[1][2]*y,d=T[2][0]*H+T[2][1]*O+T[2][2]*y;const P=q,Mt=P[0][0]*L+P[0][1]*v+P[0][2]*d,xt=P[1][0]*L+P[1][1]*v+P[1][2]*d,At=P[2][0]*L+P[2][1]*v+P[2][2]*d;L=Mt,v=xt,d=At,n[0]=L,n[1]=v,n[2]=d}function r0(c,t,s,n){a0(c,t,s,n);const o=ht,e=n[0],i=n[1],a=n[2];n[0]=Math.min(Math.max(o[0][0]*e+o[0][1]*i+o[0][2]*a,0),1),n[1]=Math.min(Math.max(o[1][0]*e+o[1][1]*i+o[1][2]*a,0),1),n[2]=Math.min(Math.max(o[2][0]*e+o[2][1]*i+o[2][2]*a,0),1)}function i0(c,t,s,n){it(c,t,s,$);const o=u($[0],Z),e=u($[1],Z),i=u($[2],Z),a=1/(D-Y),l=(o-Y)*a,_=(e-Y)*a,f=(i-Y)*a,r=z,A=r[0][0]*l+r[0][1]*_+r[0][2]*f,p=r[1][0]*l+r[1][1]*_+r[1][2]*f,h=r[2][0]*l+r[2][1]*_+r[2][2]*f,g=Q,C=Math.min(Math.max(g[0][0]*A+g[0][1]*p+g[0][2]*h,0),1),S=Math.min(Math.max(g[1][0]*A+g[1][1]*p+g[1][2]*h,0),1),X=Math.min(Math.max(g[2][0]*A+g[2][1]*p+g[2][2]*h,0),1),x=gt,H=x[0][0]*C+x[0][1]*S+x[0][2]*X,O=x[1][0]*C+x[1][1]*S+x[1][2]*X,y=x[2][0]*C+x[2][1]*S+x[2][2]*X,T=q,L=T[0][0]*H+T[0][1]*O+T[0][2]*y,v=T[1][0]*H+T[1][1]*O+T[1][2]*y,d=T[2][0]*H+T[2][1]*O+T[2][2]*y;n[0]=L,n[1]=v,n[2]=d}function l0(c,t,s,n){i0(c,t,s,n);const o=n[0],e=n[1],i=n[2],a=Q;n[0]=Math.min(Math.max(a[0][0]*o+a[0][1]*e+a[0][2]*i,0),R)*D,n[1]=Math.min(Math.max(a[1][0]*o+a[1][1]*e+a[1][2]*i,0),R)*D,n[2]=Math.min(Math.max(a[2][0]*o+a[2][1]*e+a[2][2]*i,0),R)*D}function g0(c,t,s,n,o=[0,0,0]){const e=F,i=e[0][0]*c+e[0][1]*t+e[0][2]*s,a=e[1][0]*c+e[1][1]*t+e[1][2]*s,l=e[2][0]*c+e[2][1]*t+e[2][2]*s;return f0(i,a,l,n,o),o}function f0(c,t,s,n,o=[0,0,0]){if(n==="srgb"||n==="rec709")return e0(c,t,s,n,o),o;const e=[0,0,0];return l0(c,t,s,e),n==="rec2020-pq"?(o[0]=k(e[0]),o[1]=k(e[1]),o[2]=k(e[2])):n0(e[0],e[1],e[2],o),o}function M(c){const t=c===0?"0.0":c.toPrecision(17).replace(/0+$/,"").replace(/\.$/,".0"),s=String(Number(t));return/[.e]/i.test(s)?s:`${s}.0`}function E(c){const t=(s,n)=>M(c[s][n]);return`mat3(${t(0,0)}, ${t(1,0)}, ${t(2,0)}, ${t(0,1)}, ${t(1,1)}, ${t(2,1)}, ${t(0,2)}, ${t(1,2)}, ${t(2,2)})`}function K(c){return`float[${c.length}](${c.map(M).join(", ")})`}function G(c,t){const s=t.coefsLow.length-2,n=t.coefsHigh.length-2,o=Math.log10(t.minX),e=Math.log10(t.midX),i=Math.log10(t.maxX);return`
float ${c}(float x) {
  float cLow[${t.coefsLow.length}] = ${K(t.coefsLow)};
  float cHigh[${t.coefsHigh.length}] = ${K(t.coefsHigh)};
  float logx = log10f(max(x, HALF_MIN));
  float logy;
  if (logx <= ${M(o)}) {
    logy = logx * ${M(t.slopeLow)} + ${M(Math.log10(t.minY)-t.slopeLow*o)};
  } else if (logx < ${M(e)}) {
    float coord = ${M(s-1)} * (logx - ${M(o)}) / ${M(e-o)};
    int j = int(coord);
    logy = bSplineQuad(cLow[j], cLow[j + 1], cLow[j + 2], coord - float(j));
  } else if (logx < ${M(i)}) {
    float coord = ${M(n-1)} * (logx - ${M(e)}) / ${M(i-e)};
    int j = int(coord);
    logy = bSplineQuad(cHigh[j], cHigh[j + 1], cHigh[j + 2], coord - float(j));
  } else {
    logy = logx * ${M(t.slopeHigh)} + ${M(Math.log10(t.maxY)-t.slopeHigh*i)};
  }
  return pow(10.0, logy);
}
`}function M0(){return`
const float ACESCCT_CUT_LIN = 0.0078125;
const float ACESCCT_CUT_LOG = 0.155251141552511;
const float ACESCCT_A = 10.5402377416545;
const float ACESCCT_B = 0.0729055341958355;
const float ACESCCT_WHITE = ${M(pt)};
float acescctEncode1(float l) {
  return l <= ACESCCT_CUT_LIN ? ACESCCT_A * l + ACESCCT_B : (log2(l) + 9.72) / 17.52;
}
float acescctDecode1(float c) {
  return c <= ACESCCT_CUT_LOG ? (c - ACESCCT_B) / ACESCCT_A : exp2(c * 17.52 - 9.72);
}
vec3 acescctEncodeV(vec3 l) { return vec3(acescctEncode1(l.r), acescctEncode1(l.g), acescctEncode1(l.b)); }
vec3 acescctDecodeV(vec3 c) { return vec3(acescctDecode1(c.r), acescctDecode1(c.g), acescctDecode1(c.b)); }
`}function _0(){return`
const float HALF_MIN = 5.96046448e-8;
const float HALF_MAX = 65504.0;
const mat3 ACES_AP0_TO_AP1 = ${E(B)};
const mat3 ACES_AP1_TO_AP0 = ${E(F)};
const mat3 ACES_AP1_TO_XYZ = ${E(z)};
const mat3 ACES_XYZ_TO_AP1 = ${E(ot)};
const mat3 ACES_D60_TO_D65 = ${E(q)};
const mat3 ACES_XYZ_TO_REC709 = ${E(ht)};
const mat3 ACES_XYZ_TO_REC2020 = ${E(Q)};
const mat3 ACES_REC2020_TO_XYZ = ${E(gt)};
const mat3 ACES_RRT_SAT = ${E(at)};
const mat3 ACES_ODT_SAT = ${E(rt)};
const vec3 ACES_AP1_Y = vec3(${tt.map(M).join(", ")});

float log10f(float x) { return log(x) * 0.43429448190325176; }

float bSplineQuad(float c0, float c1, float c2, float t) {
  return (0.5 * c0 - c1 + 0.5 * c2) * t * t + (-c0 + c1) * t + 0.5 * c0 + 0.5 * c1;
}
${G("acesRrtSpline",b)}
${G("acesOdtSpline",N)}
${G("acesHdrSpline",Z)}

float acesSigmoid(float x) {
  float t = max(1.0 - abs(x / 2.0), 0.0);
  return (1.0 + sign(x) * (1.0 - t * t)) / 2.0;
}
float acesCubicBasis(float x, float w) {
  float y = 0.0;
  if (x > -w / 2.0 && x < w / 2.0) {
    float coord = (x + w / 2.0) * 4.0 / w;
    int j = int(coord);
    float t = coord - float(j);
    float t2 = t * t;
    float t3 = t2 * t;
    if (j == 3) y = t3 * (-1.0 / 6.0) + t2 * (3.0 / 6.0) + t * (-3.0 / 6.0) + 1.0 / 6.0;
    else if (j == 2) y = t3 * (3.0 / 6.0) + t2 * (-6.0 / 6.0) + 4.0 / 6.0;
    else if (j == 1) y = t3 * (-3.0 / 6.0) + t2 * (3.0 / 6.0) + t * (3.0 / 6.0) + 1.0 / 6.0;
    else if (j == 0) y = t3 * (1.0 / 6.0);
  }
  return y * 3.0 / 2.0;
}

vec3 acesRrtSweeteners(vec3 aces) {
  float mx = max(aces.r, max(aces.g, aces.b));
  float mn = min(aces.r, min(aces.g, aces.b));
  float saturation = (max(mx, 1e-10) - max(mn, 1e-10)) / max(mx, 1e-2);
  float chroma = sqrt(max(aces.b * (aces.b - aces.g) + aces.g * (aces.g - aces.r) + aces.r * (aces.r - aces.b), 0.0));
  float yc = (aces.b + aces.g + aces.r + 1.75 * chroma) / 3.0;
  float s = acesSigmoid((saturation - 0.4) / 0.2);
  float glowGain = ${M(.05)} * s;
  float glowMid = ${M(.08)};
  float glow = yc <= 2.0 / 3.0 * glowMid ? glowGain : (yc >= 2.0 * glowMid ? 0.0 : glowGain * (glowMid / yc - 0.5));
  aces *= 1.0 + glow;
  float weight = 0.0;
  if (!(aces.r == aces.g && aces.g == aces.b)) {
    float hue = degrees(atan(sqrt(3.0) * (aces.g - aces.b), 2.0 * aces.r - aces.g - aces.b));
    if (hue < 0.0) hue += 360.0;
    float centered = hue;
    if (centered > 180.0) centered -= 360.0;
    weight = acesCubicBasis(centered, 135.0);
  }
  aces.r = aces.r + weight * saturation * (0.03 - aces.r) * (1.0 - 0.82);
  aces = clamp(aces, 0.0, HALF_MAX);
  vec3 rgbPre = clamp(ACES_AP0_TO_AP1 * aces, 0.0, HALF_MAX);
  return ACES_RRT_SAT * rgbPre;
}

vec3 acesSrgbOetf(vec3 y) {
  float yb = pow(0.055 * 2.4 / (1.4 * 1.055), 2.4);
  float rs = pow(1.4 / 0.055, 1.4) * pow(1.055 / 2.4, 2.4);
  return vec3(
    y.r >= yb ? 1.055 * pow(y.r, 1.0 / 2.4) - 0.055 : y.r * rs,
    y.g >= yb ? 1.055 * pow(y.g, 1.0 / 2.4) - 0.055 : y.g * rs,
    y.b >= yb ? 1.055 * pow(y.b, 1.0 / 2.4) - 0.055 : y.b * rs
  );
}

vec3 acesSdrXyz(vec3 ap0) {
  vec3 pre = acesRrtSweeteners(ap0);
  vec3 rrt = vec3(acesRrtSpline(pre.r), acesRrtSpline(pre.g), acesRrtSpline(pre.b));
  vec3 oces = ACES_AP1_TO_AP0 * rrt;
  vec3 rgbPre = ACES_AP0_TO_AP1 * oces;
  vec3 post = vec3(acesOdtSpline(rgbPre.r), acesOdtSpline(rgbPre.g), acesOdtSpline(rgbPre.b));
  vec3 lin = (post - ${M(.02)}) / ${M(48-.02)};
  vec3 xyz0 = ACES_AP1_TO_XYZ * lin;
  float sum = xyz0.x + xyz0.y + xyz0.z;
  if (sum == 0.0) sum = 1e-10;
  vec2 xy = xyz0.xy / sum;
  float Y = pow(clamp(xyz0.y, 0.0, HALF_MAX), 0.9811);
  float yy = max(xy.y, 1e-10);
  vec3 dim = ACES_XYZ_TO_AP1 * vec3(xy.x * Y / yy, Y, (1.0 - xy.x - xy.y) * Y / yy);
  vec3 sat = ACES_ODT_SAT * dim;
  vec3 xyz = ACES_D60_TO_D65 * (ACES_AP1_TO_XYZ * sat);
  return xyz;
}

vec3 acesSdrLinear(vec3 ap0) {
  return clamp(ACES_XYZ_TO_REC709 * acesSdrXyz(ap0), 0.0, 1.0);
}

vec3 acesSdrDisplay(vec3 ap0, bool srgb) {
  vec3 display = acesSdrLinear(ap0);
  return srgb ? acesSrgbOetf(display) : pow(display, vec3(1.0 / 2.4));
}

vec3 acesHdrXyz(vec3 ap0) {
  vec3 pre = acesRrtSweeteners(ap0);
  vec3 tone = vec3(acesHdrSpline(pre.r), acesHdrSpline(pre.g), acesHdrSpline(pre.b));
  vec3 lin = (tone - ${M(Y)}) / ${M(D-Y)};
  vec3 xyz = ACES_AP1_TO_XYZ * lin;
  vec3 limited = clamp(ACES_XYZ_TO_REC2020 * xyz, 0.0, 1.0);
  vec3 xyzLimited = ACES_REC2020_TO_XYZ * limited;
  return ACES_D60_TO_D65 * xyzLimited;
}

vec3 acesHdrNits(vec3 ap0) {
  return clamp(ACES_XYZ_TO_REC2020 * acesHdrXyz(ap0), 0.0, HALF_MAX) * ${M(D)};
}

float acesHlgOetf1(float e) {
  return e <= 1.0 / 12.0 ? sqrt(3.0 * e) : 0.17883277 * log(12.0 * e - 0.28466892) + 0.55991073;
}

vec3 acesOutputV(vec3 acescg, int outId) {
  vec3 ap0 = ACES_AP1_TO_AP0 * acescg;
  if (outId <= 2) return acesSdrDisplay(ap0, outId == 1);
  vec3 nits = acesHdrNits(ap0);
  if (outId == 3) return pqEncodeNitsV(nits);
  float yd = dot(nits, vec3(0.2627, 0.678, 0.0593));
  if (yd <= 0.0) return vec3(0.0);
  float k = pow(yd / 1000.0, (1.0 - 1.2) / 1.2);
  vec3 scene = k * nits / 1000.0;
  return vec3(acesHlgOetf1(scene.r), acesHlgOetf1(scene.g), acesHlgOetf1(scene.b));
}
`}function x0(){return _0().split("float acesHlgOetf1")[0]}export{a0 as a,i0 as b,x0 as c,M0 as d,_0 as e,g0 as f};
