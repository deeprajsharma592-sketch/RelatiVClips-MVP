const F=["hueVsSat","hueVsHue","hueVsLuma","lumaVsSat"],J=256;const x={hueVsSat:{label:"Hue vs Sat",periodic:!0,description:"Raise or lower saturation for one range of hues."},hueVsHue:{label:"Hue vs Hue",periodic:!0,description:"Rotate one range of hues (up to 90 degrees either way)."},hueVsLuma:{label:"Hue vs Luma",periodic:!0,description:"Lighten or darken one range of hues."},lumaVsSat:{label:"Luma vs Sat",periodic:!1,description:"Raise or lower saturation in the shadows, mids or highlights."}};function E(){return[{x:0,y:.5},{x:1,y:.5}]}function I(){return{hueVsSat:E(),hueVsHue:E(),hueVsLuma:E(),lumaVsSat:E()}}const K=I();function S(t){return!t||t.length===0?!0:t.every(e=>Math.abs(e.y-.5)<1e-6)}function M(t){return t?F.every(e=>S(t[e])):!0}function m(t){return t<0?0:t>1?1:t}function z(t,e,n){const o=m((n-t)/(e-t));return o*o*(3-2*o)}function D(t){const e=(t??[]).filter(o=>Number.isFinite(o.x)&&Number.isFinite(o.y)).map(o=>({x:m(o.x),y:m(o.y)})).sort((o,r)=>o.x-r.x),n=[];for(const o of e){const r=n[n.length-1];r&&Math.abs(r.x-o.x)<1e-4?n[n.length-1]=o:n.push(o)}return n}function G(t){const e=t.length;if(e===1)return()=>t[0].y;const n=[];for(let r=0;r<e-1;r++)n.push((t[r+1].y-t[r].y)/(t[r+1].x-t[r].x));const o=new Array(e).fill(0);o[0]=n[0],o[e-1]=n[e-2];for(let r=1;r<e-1;r++)o[r]=n[r-1]*n[r]<=0?0:(n[r-1]+n[r])/2;for(let r=0;r<e-1;r++){if(Math.abs(n[r])<1e-12){o[r]=0,o[r+1]=0;continue}const s=o[r]/n[r],u=o[r+1]/n[r],a=s*s+u*u;if(a>9){const i=3/Math.sqrt(a);o[r]=i*s*n[r],o[r+1]=i*u*n[r]}}return r=>{if(r<=t[0].x)return t[0].y;if(r>=t[e-1].x)return t[e-1].y;let s=0;for(;s<e-2&&r>t[s+1].x;)s++;const u=t[s],a=t[s+1],i=a.x-u.x,l=(r-u.x)/i,h=l*l,f=h*l;return(2*f-3*h+1)*u.y+(f-2*h+l)*i*o[s]+(-2*f+3*h)*a.y+(f-h)*i*o[s+1]}}function g(t,e){const n=new Float32Array(256),o=D(t);if(o.length===0||S(o))return n.fill(.5),n;let r=o;if(e){let a=o;a.length>1&&a[0].x<1e-4&&a[a.length-1].x>1-1e-4&&(a=[{x:0,y:(a[0].y+a[a.length-1].y)/2},...a.slice(1,-1)]),r=[...a.map(i=>({x:i.x-1,y:i.y})),...a,...a.map(i=>({x:i.x+1,y:i.y}))]}const s=G(r),u=e?256:255;for(let a=0;a<256;a++)n[a]=m(s(a/u));return n}function H(t,e,n){const o=t.length;if(n){const l=(e-Math.floor(e))*o,h=Math.floor(l),f=l-h,d=t[h%o],_=t[(h+1)%o];return d+(_-d)*f}const r=m(e)*(o-1),s=Math.floor(r),u=Math.min(o-1,s+1),a=r-s;return t[s]+(t[u]-t[s])*a}function Q(t){return{hueVsSat:g(t.hueVsSat,x.hueVsSat.periodic),hueVsHue:g(t.hueVsHue,x.hueVsHue.periodic),hueVsLuma:g(t.hueVsLuma,x.hueVsLuma.periodic),lumaVsSat:g(t.lumaVsSat,x.lumaVsSat.periodic)}}function X(t){const e=new Float32Array(1024);for(let n=0;n<256;n++)e[n*4]=t.hueVsSat[n],e[n*4+1]=t.hueVsHue[n],e[n*4+2]=t.hueVsLuma[n],e[n*4+3]=t.lumaVsSat[n];return e}function q(t,e,n){const o=Math.max(t,e,n),r=Math.min(t,e,n),s=(o+r)/2;if(o===r)return[0,0,s];const u=o-r,a=s>.5?u/(2-o-r):u/(o+r);let i;return o===t?i=(e-n)/u+(e<n?6:0):o===e?i=(n-t)/u+2:i=(t-e)/u+4,[i/6,a,s]}function p(t,e,n){return n<0&&(n+=1),n>1&&(n-=1),n<1/6?t+(e-t)*6*n:n<1/2?e:n<2/3?t+(e-t)*(2/3-n)*6:t}function O(t,e,n){if(e===0)return[n,n,n];const o=n<.5?n*(1+e):n+e-n*e,r=2*n-o;return[p(r,o,t+1/3),p(r,o,t),p(r,o,t-1/3)]}function tt(t,e,n,o){const r=m(t),s=m(e),u=m(n),a=.2126*r+.7152*s+.0722*u,[i,l,h]=q(r,s,u),f=z(0,.08,l),d=H(o.hueVsSat,i,!0),_=H(o.hueVsHue,i,!0),T=H(o.hueVsLuma,i,!0),R=H(o.lumaVsSat,a,!1),N=(1+(2*d-1)*f)*(2*R),L=i+(_-.5)*.5*f,w=m(l*N),A=m(h+(T-.5)*.5*f);return O(L-Math.floor(L),w,A)}const et=`
uniform sampler2D u_hueCurves;

vec3 hcRgb2Hsl(vec3 c) {
  float maxC = max(max(c.r, c.g), c.b);
  float minC = min(min(c.r, c.g), c.b);
  float l = (maxC + minC) / 2.0;
  if (maxC == minC) return vec3(0.0, 0.0, l);
  float d = maxC - minC;
  float s = l > 0.5 ? d / (2.0 - maxC - minC) : d / (maxC + minC);
  float h;
  if (maxC == c.r) h = (c.g - c.b) / d + (c.g < c.b ? 6.0 : 0.0);
  else if (maxC == c.g) h = (c.b - c.r) / d + 2.0;
  else h = (c.r - c.g) / d + 4.0;
  return vec3(h / 6.0, s, l);
}

float hcHueChannel(float p, float q, float t) {
  if (t < 0.0) t += 1.0;
  if (t > 1.0) t -= 1.0;
  if (t < 1.0 / 6.0) return p + (q - p) * 6.0 * t;
  if (t < 1.0 / 2.0) return q;
  if (t < 2.0 / 3.0) return p + (q - p) * (2.0 / 3.0 - t) * 6.0;
  return p;
}

vec3 hcHsl2Rgb(vec3 hsl) {
  if (hsl.y == 0.0) return vec3(hsl.z);
  float q = hsl.z < 0.5 ? hsl.z * (1.0 + hsl.y) : hsl.z + hsl.y - hsl.z * hsl.y;
  float p = 2.0 * hsl.z - q;
  return vec3(
    hcHueChannel(p, q, hsl.x + 1.0 / 3.0),
    hcHueChannel(p, q, hsl.x),
    hcHueChannel(p, q, hsl.x - 1.0 / 3.0)
  );
}

vec4 hcFetch(int index) {
  return texelFetch(u_hueCurves, ivec2(index, 0), 0);
}

vec4 hcSamplePeriodic(float x) {
  float wrapped = x - floor(x);
  float position = wrapped * 256.0;
  float lower = floor(position);
  float fraction = position - lower;
  int i0 = int(lower) % 256;
  int i1 = (i0 + 1) % 256;
  return mix(hcFetch(i0), hcFetch(i1), fraction);
}

vec4 hcSampleClamped(float x) {
  float position = clamp(x, 0.0, 1.0) * 255.0;
  float lower = floor(position);
  float fraction = position - lower;
  int i0 = int(lower);
  int i1 = min(255, i0 + 1);
  return mix(hcFetch(i0), hcFetch(i1), fraction);
}

vec3 applyHueCurves(vec3 rgb) {
  vec3 c = clamp(rgb, 0.0, 1.0);
  float luma = dot(c, vec3(0.2126, 0.7152, 0.0722));
  vec3 hsl = hcRgb2Hsl(c);
  float weight = smoothstep(0.0, ${.08.toFixed(2)}, hsl.y);
  vec4 byHue = hcSamplePeriodic(hsl.x);
  vec4 byLuma = hcSampleClamped(luma);
  float satGain = (1.0 + (2.0 * byHue.r - 1.0) * weight) * (2.0 * byLuma.a);
  float nextHue = hsl.x + (byHue.g - 0.5) * ${.5.toFixed(2)} * weight;
  float nextSat = clamp(hsl.y * satGain, 0.0, 1.0);
  float nextLight = clamp(hsl.z + (byHue.b - 0.5) * ${.5.toFixed(2)} * weight, 0.0, 1.0);
  return hcHsl2Rgb(vec3(nextHue - floor(nextHue), nextSat, nextLight));
}
`,nt={shadows:{r:0,g:0,b:0},midtones:{r:0,g:0,b:0},highlights:{r:0,g:0,b:0},shadowsLift:0,midtonesGamma:1,highlightsGain:1},rt={rgb:[{x:0,y:0},{x:1,y:1}],red:[{x:0,y:0},{x:1,y:1}],green:[{x:0,y:0},{x:1,y:1}],blue:[{x:0,y:0},{x:1,y:1}]},ot={hue:[0,0,0,0,0,0,0,0],saturation:[0,0,0,0,0,0,0,0],luminance:[0,0,0,0,0,0,0,0]},st={exposure:0,contrast:0,highlights:0,shadows:0,whites:0,blacks:0},at={amount:0,midpoint:.5,roundness:0,feather:.5},v=1e-6;function c(t,e){return Math.abs(t-e)<v}function y(t){return c(t.r,0)&&c(t.g,0)&&c(t.b,0)}function U(t){if(!t||t.length===0)return!0;if(t.length!==2)return!1;const[e,n]=t;return c(e.x,0)&&c(e.y,0)&&c(n.x,1)&&c(n.y,1)}function C(t){return!t||t.length===0?!0:t.every(e=>c(e,0))}function k(t){return t?y(t.shadows)&&y(t.midtones)&&y(t.highlights)&&c(t.shadowsLift,0)&&c(t.midtonesGamma,1)&&c(t.highlightsGain,1):!0}function Z(t){return t?U(t.rgb)&&U(t.red)&&U(t.green)&&U(t.blue):!0}function b(t){return!t||!(!!t.data&&t.data.length>0||!!t.floatData&&t.floatData.length>0||!!t.curve1d)||t.size<=0?!0:c(t.intensity,0)}function Y(t){return t?C(t.hue)&&C(t.saturation)&&C(t.luminance):!0}function P(t){return t?c(t.exposure,0)&&c(t.contrast,0)&&c(t.highlights,0)&&c(t.shadows,0)&&c(t.whites,0)&&c(t.blacks,0):!0}function $(t){return!t||c(t.amount,0)}function it(t){return k(t.colorWheels)&&Z(t.curves)&&b(t.lut)&&b(t.inputLut)&&Y(t.hsl)&&c(t.temperature??0,0)&&c(t.tint??0,0)&&P(t.tone)&&$(t.vignette)&&(t.pipelineVersion!==2||M(t.hueCurves))}function V(t){const e=t.size;return!!t.floatData&&Number.isInteger(e)&&e>=2&&t.floatData.length>=e*e*e*3}function W(t){const e=t.size;return Number.isInteger(e)&&e>=2&&t.data.length>=e*e*e*3}function B(t){return!!t&&Number.isInteger(t.size)&&t.size>=2&&t.data.length>=t.size*3&&[0,1,2].every(e=>t.domainMax[e]>t.domainMin[e])}function ut(t){return V(t)||W(t)||B(t.curve1d)}function ct(t){const e=t.size*t.size*t.size*3,n=new Float32Array(e);if(V(t)){const o=t.floatData;for(let r=0;r<e;r++)n[r]=o[r]}else for(let o=0;o<e;o++)n[o]=t.data[o]/255;return n}function j(t,e){const n=new Float32Array(e*4);for(let o=0,r=0,s=0;o<e;o++,r+=4,s+=3)n[r]=t[s],n[r+1]=t[s+1],n[r+2]=t[s+2],n[r+3]=1;return n}function ht(t){return j(t.data,t.size)}function lt(t,e,n){const o=t.size-1;let r=(n-t.domainMin[e])/(t.domainMax[e]-t.domainMin[e]);r=r<0?0:r>1?1:r;const s=r*o,u=Math.min(Math.floor(s),o),a=Math.min(u+1,o),i=s-u;return t.data[u*3+e]*(1-i)+t.data[a*3+e]*i}export{I as A,E as B,O as C,nt as D,D as E,q as F,H as G,et as H,V as I,W as J,P as a,k as b,M as c,Q as d,b as e,$ as f,Z as g,Y as h,it as i,tt as j,J as k,B as l,ut as m,ht as n,j as o,X as p,rt as q,ct as r,lt as s,ot as t,K as u,st as v,at as w,x,F as y,g as z};
