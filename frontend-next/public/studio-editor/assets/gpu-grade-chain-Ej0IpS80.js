import{r as Le,a as Ge}from"./renderer-factory-rjQtAX2f.js";import{H as Ae,p as ge,k as ie,l as ve,m as pe,n as xe,o as be,r as Te,i as Pe}from"./lut-tables-CqpNFMVl.js";import{t as Se,r as De}from"./gl-context-BUfdurFg.js";import{p as _e,a as Me,b as Fe,c as le,d as Ie,T as V,e as ze,f as Be}from"./lumetri-pipeline-DxjzW-oL.js";import{f as ke,i as We,g as qe,d as Ne}from"./pro-effects-ByE-e7f5.js";const Oe=`#version 300 es
precision highp float;

in vec2 a_position;
in vec2 a_texCoord;

out vec2 v_texCoord;

void main() {
 gl_Position = vec4(a_position, 0.0, 1.0);
 v_texCoord = a_texCoord;
}
`,Xe=`#version 300 es
precision highp float;

in vec2 v_texCoord;
out vec4 fragColor;

uniform sampler2D u_texture;
uniform vec3 u_shadows;
uniform vec3 u_midtones;
uniform vec3 u_highlights;
uniform float u_shadowsLift;
uniform float u_midtonesGamma;
uniform float u_highlightsGain;

void main() {
 vec4 color = texture(u_texture, v_texCoord);
 float luma = dot(color.rgb, vec3(0.299, 0.587, 0.114));
 float shadowWeight = 1.0 - smoothstep(0.0, 0.5, luma);
 float highlightWeight = smoothstep(0.5, 1.0, luma);
 float midtoneWeight = 1.0 - shadowWeight - highlightWeight;
 vec3 rgb = color.rgb;
 rgb += u_shadows * shadowWeight;
 rgb += u_midtones * midtoneWeight;
 rgb += u_highlights * highlightWeight;
 rgb = rgb + u_shadowsLift * shadowWeight;
 rgb = pow(rgb, vec3(1.0 / u_midtonesGamma));
 rgb = rgb * (1.0 + (u_highlightsGain - 1.0) * highlightWeight);
 
 fragColor = vec4(clamp(rgb, 0.0, 1.0), color.a);
}
`,He=`#version 300 es
precision highp float;

in vec2 v_texCoord;
out vec4 fragColor;

uniform sampler2D u_texture;
uniform sampler2D u_curveLUT;

void main() {
 vec4 color = texture(u_texture, v_texCoord);
 float r = texture(u_curveLUT, vec2(color.r, 0.125)).r;
 float g = texture(u_curveLUT, vec2(color.g, 0.375)).r;
 float b = texture(u_curveLUT, vec2(color.b, 0.625)).r;
 float masterR = texture(u_curveLUT, vec2(r, 0.875)).r;
 float masterG = texture(u_curveLUT, vec2(g, 0.875)).r;
 float masterB = texture(u_curveLUT, vec2(b, 0.875)).r;
 
 fragColor = vec4(masterR, masterG, masterB, color.a);
}
`,Ve=`#version 300 es
precision highp float;

in vec2 v_texCoord;
out vec4 fragColor;

uniform sampler2D u_texture;
uniform float u_hue[8];
uniform float u_saturation[8];
uniform float u_luminance[8];

vec3 rgb2hsl(vec3 c) {
 float maxC = max(max(c.r, c.g), c.b);
 float minC = min(min(c.r, c.g), c.b);
 float l = (maxC + minC) / 2.0;
 
 if (maxC == minC) {
 return vec3(0.0, 0.0, l);
 }
 
 float d = maxC - minC;
 float s = l > 0.5 ? d / (2.0 - maxC - minC) : d / (maxC + minC);
 
 float h;
 if (maxC == c.r) {
 h = (c.g - c.b) / d + (c.g < c.b ? 6.0 : 0.0);
 } else if (maxC == c.g) {
 h = (c.b - c.r) / d + 2.0;
 } else {
 h = (c.r - c.g) / d + 4.0;
 }
 h /= 6.0;
 
 return vec3(h, s, l);
}

float hue2rgb(float p, float q, float t) {
 if (t < 0.0) t += 1.0;
 if (t > 1.0) t -= 1.0;
 if (t < 1.0/6.0) return p + (q - p) * 6.0 * t;
 if (t < 1.0/2.0) return q;
 if (t < 2.0/3.0) return p + (q - p) * (2.0/3.0 - t) * 6.0;
 return p;
}

vec3 hsl2rgb(vec3 hsl) {
 if (hsl.y == 0.0) {
 return vec3(hsl.z);
 }
 
 float q = hsl.z < 0.5 ? hsl.z * (1.0 + hsl.y) : hsl.z + hsl.y - hsl.z * hsl.y;
 float p = 2.0 * hsl.z - q;
 
 float r = hue2rgb(p, q, hsl.x + 1.0/3.0);
 float g = hue2rgb(p, q, hsl.x);
 float b = hue2rgb(p, q, hsl.x - 1.0/3.0);
 
 return vec3(r, g, b);
}

void main() {
 vec4 color = texture(u_texture, v_texCoord);
 vec3 hsl = rgb2hsl(color.rgb);
 
 // Determine which hue range this pixel falls into (8 ranges)
 int hueIndex = int(hsl.x * 8.0) % 8;
 hsl.x = fract(hsl.x + u_hue[hueIndex] / 360.0);
 hsl.y = clamp(hsl.y + u_saturation[hueIndex], 0.0, 1.0);
 hsl.z = clamp(hsl.z + u_luminance[hueIndex], 0.0, 1.0);
 
 vec3 rgb = hsl2rgb(hsl);
 fragColor = vec4(rgb, color.a);
}
`,je=`#version 300 es
precision highp float;
precision highp sampler3D;

in vec2 v_texCoord;
out vec4 fragColor;

uniform sampler2D u_texture;
uniform sampler3D u_lut;
uniform sampler2D u_lutCurve;
uniform bool u_useCurve;
uniform float u_lutSize;
uniform float u_curveSize;
uniform vec3 u_domainMin;
uniform vec3 u_domainMax;
uniform float u_intensity;

vec3 lutTexel(ivec3 p) { return texelFetch(u_lut, p, 0).rgb; }

// Trilinear lookup of the RGBA32F table, done by hand with texelFetch so no float-linear extension is needed.
vec3 sampleLut3d(vec3 c) {
  float m = u_lutSize - 1.0;
  vec3 idx = clamp(c, 0.0, 1.0) * m;
  vec3 f0 = floor(idx);
  vec3 fr = idx - f0;
  ivec3 i0 = ivec3(f0);
  ivec3 i1 = min(i0 + ivec3(1), ivec3(int(m)));
  vec3 c00 = mix(lutTexel(ivec3(i0.x, i0.y, i0.z)), lutTexel(ivec3(i1.x, i0.y, i0.z)), fr.x);
  vec3 c10 = mix(lutTexel(ivec3(i0.x, i1.y, i0.z)), lutTexel(ivec3(i1.x, i1.y, i0.z)), fr.x);
  vec3 c01 = mix(lutTexel(ivec3(i0.x, i0.y, i1.z)), lutTexel(ivec3(i1.x, i0.y, i1.z)), fr.x);
  vec3 c11 = mix(lutTexel(ivec3(i0.x, i1.y, i1.z)), lutTexel(ivec3(i1.x, i1.y, i1.z)), fr.x);
  return mix(mix(c00, c10, fr.y), mix(c01, c11, fr.y), fr.z);
}

// Exact 1D per-channel curve over the file's domain.
vec3 sampleCurve(vec3 v) {
  float m = u_curveSize - 1.0;
  vec3 t = clamp((v - u_domainMin) / (u_domainMax - u_domainMin), 0.0, 1.0) * m;
  vec3 f0 = min(floor(t), vec3(m));
  vec3 fr = t - f0;
  ivec3 i0 = ivec3(f0);
  ivec3 i1 = min(i0 + ivec3(1), ivec3(int(m)));
  return vec3(
    mix(texelFetch(u_lutCurve, ivec2(i0.x, 0), 0).r, texelFetch(u_lutCurve, ivec2(i1.x, 0), 0).r, fr.x),
    mix(texelFetch(u_lutCurve, ivec2(i0.y, 0), 0).g, texelFetch(u_lutCurve, ivec2(i1.y, 0), 0).g, fr.y),
    mix(texelFetch(u_lutCurve, ivec2(i0.z, 0), 0).b, texelFetch(u_lutCurve, ivec2(i1.z, 0), 0).b, fr.z)
  );
}

void main() {
  vec4 color = texture(u_texture, v_texCoord);
  vec3 lutColor = u_useCurve ? sampleCurve(color.rgb) : sampleLut3d(color.rgb);
  vec3 result = mix(color.rgb, lutColor, u_intensity);
  fragColor = vec4(result, color.a);
}
`,$e=`#version 300 es
precision highp float;
precision highp int;
precision highp sampler2D;

in vec2 v_texCoord;
out vec4 fragColor;

uniform sampler2D u_texture;
uniform sampler2D u_toneCurve;
uniform bool u_useTone;
uniform bool u_useWheels;
uniform bool u_useHue;
uniform vec3 u_shadows;
uniform vec3 u_midtones;
uniform vec3 u_highlights;
uniform float u_shadowsLift;
uniform float u_midtonesGamma;
uniform float u_highlightsGain;
${Ae}

float toneSample(float x) {
 float position = clamp(x, 0.0, 1.0) * 255.0;
 float lower = floor(position);
 float fraction = position - lower;
 int i0 = int(lower);
 int i1 = min(255, i0 + 1);
 float a = texelFetch(u_toneCurve, ivec2(i0, 0), 0).r;
 float b = texelFetch(u_toneCurve, ivec2(i1, 0), 0).r;
 return a + (b - a) * fraction;
}

void main() {
 vec4 color = texture(u_texture, v_texCoord);
 vec3 rgb = color.rgb;
 if (u_useTone) {
 rgb = vec3(toneSample(rgb.r), toneSample(rgb.g), toneSample(rgb.b));
 }
 if (u_useWheels) {
 float luma = dot(rgb, vec3(0.299, 0.587, 0.114));
 float shadowWeight = 1.0 - smoothstep(0.0, 0.5, luma);
 float highlightWeight = smoothstep(0.5, 1.0, luma);
 float midtoneWeight = 1.0 - shadowWeight - highlightWeight;
 vec3 w = rgb;
 w += u_shadows * shadowWeight;
 w += u_midtones * midtoneWeight;
 w += u_highlights * highlightWeight;
 w += u_shadowsLift * shadowWeight;
 w = pow(max(w, vec3(0.0)), vec3(1.0 / u_midtonesGamma));
 w = w * (1.0 + (u_highlightsGain - 1.0) * highlightWeight);
 rgb = clamp(w, 0.0, 1.0);
 }
 if (u_useHue) {
 rgb = applyHueCurves(rgb);
 }
 fragColor = vec4(clamp(rgb, 0.0, 1.0), color.a);
}
`,Ye={colorWheels:Xe,curves:He,hsl:Ve,lut:je,fused:$e};function B(a){const r=new Uint8Array(256),e=[...a].sort((i,t)=>i.x-t.x);if((e.length===0||e[0].x>0)&&e.unshift({x:0,y:0}),e[e.length-1].x<1&&e.push({x:1,y:1}),e.length===2){for(let i=0;i<256;i++){const n=(i/255-e[0].x)/(e[1].x-e[0].x),s=e[0].y+n*(e[1].y-e[0].y);r[i]=Math.round(Math.max(0,Math.min(255,s*255)))}return r}for(let i=0;i<256;i++){const t=i/255;let n=t;for(let s=0;s<e.length-1;s++)if(t>=e[s].x&&t<=e[s+1].x){const o=s>0?e[s-1]:e[s],l=e[s],u=e[s+1],g=s+2<e.length?e[s+2]:e[s+1],c=(t-l.x)/(u.x-l.x),h=c*c,m=h*c;n=.5*(2*l.y+(-o.y+u.y)*c+(2*o.y-5*l.y+4*u.y-g.y)*h+(-o.y+3*l.y-3*u.y+g.y)*m);break}r[i]=Math.round(Math.max(0,Math.min(255,n*255)))}return r}class pt{canvas=null;gl=null;shaders=new Map;quadBuffer=null;texCoordBuffer=null;curveLUTTexture=null;width;height;initialized=!1;_cpuCanvas=null;_cpuCtx=null;constructor(r=1920,e=1080){this.width=r,this.height=e}initialize(){if(this.initialized)return;this.canvas=new OffscreenCanvas(this.width,this.height);const r=this.canvas.getContext("webgl2",{preserveDrawingBuffer:!0,premultipliedAlpha:!0,alpha:!0});if(!r)throw new Error("WebGL2 not supported");this.gl=Se(r),this.quadBuffer=r.createBuffer(),r.bindBuffer(r.ARRAY_BUFFER,this.quadBuffer),r.bufferData(r.ARRAY_BUFFER,new Float32Array([-1,-1,1,-1,-1,1,1,1]),r.STATIC_DRAW),this.texCoordBuffer=r.createBuffer(),r.bindBuffer(r.ARRAY_BUFFER,this.texCoordBuffer),r.bufferData(r.ARRAY_BUFFER,new Float32Array([0,1,1,1,0,0,1,0]),r.STATIC_DRAW),this.initialized=!0}getShader(r){let e=this.shaders.get(r);return e||(this.compileShader(r,Oe,Ye[r]),e=this.shaders.get(r)),e}compileShader(r,e,i){const t=this.gl,n=t.createShader(t.VERTEX_SHADER);if(t.shaderSource(n,e),t.compileShader(n),!t.getShaderParameter(n,t.COMPILE_STATUS))throw new Error(`Vertex shader error: ${t.getShaderInfoLog(n)}`);const s=t.createShader(t.FRAGMENT_SHADER);if(t.shaderSource(s,i),t.compileShader(s),!t.getShaderParameter(s,t.COMPILE_STATUS))throw new Error(`Fragment shader error: ${t.getShaderInfoLog(s)}`);const o=t.createProgram();if(t.attachShader(o,n),t.attachShader(o,s),t.linkProgram(o),!t.getProgramParameter(o,t.LINK_STATUS))throw new Error(`Program link error: ${t.getProgramInfoLog(o)}`);const l=new Map,u=t.getProgramParameter(o,t.ACTIVE_UNIFORMS);for(let h=0;h<u;h++){const m=t.getActiveUniform(o,h);if(m){const v=t.getUniformLocation(o,m.name);v&&l.set(m.name,v)}}const g=new Map,c=t.getProgramParameter(o,t.ACTIVE_ATTRIBUTES);for(let h=0;h<c;h++){const m=t.getActiveAttrib(o,h);m&&g.set(m.name,t.getAttribLocation(o,m.name))}this.shaders.set(r,{program:o,uniforms:l,attributes:g}),t.deleteShader(n),t.deleteShader(s)}async applyColorWheels(r,e){const i=performance.now();this.ensureInitialized();const t=this.gl,n=this.getShader("colorWheels");this.canvas&&(this.canvas.width!==r.width||this.canvas.height!==r.height)&&(this.canvas.width=r.width,this.canvas.height=r.height,this.width=r.width,this.height=r.height);const s=this.uploadTexture(r);t.bindFramebuffer(t.FRAMEBUFFER,null),t.viewport(0,0,this.width,this.height),t.useProgram(n.program),t.activeTexture(t.TEXTURE0),t.bindTexture(t.TEXTURE_2D,s);const o=n.uniforms.get("u_texture");o&&t.uniform1i(o,0);const l=n.uniforms.get("u_shadows"),u=n.uniforms.get("u_midtones"),g=n.uniforms.get("u_highlights"),c=n.uniforms.get("u_shadowsLift"),h=n.uniforms.get("u_midtonesGamma"),m=n.uniforms.get("u_highlightsGain");return l&&t.uniform3f(l,e.shadows.r,e.shadows.g,e.shadows.b),u&&t.uniform3f(u,e.midtones.r,e.midtones.g,e.midtones.b),g&&t.uniform3f(g,e.highlights.r,e.highlights.g,e.highlights.b),c&&t.uniform1f(c,e.shadowsLift),h&&t.uniform1f(h,e.midtonesGamma),m&&t.uniform1f(m,e.highlightsGain),this.setupVertexAttributes(n),t.drawArrays(t.TRIANGLE_STRIP,0,4),t.deleteTexture(s),{image:await createImageBitmap(this.canvas),processingTime:performance.now()-i}}async applyFusedGradingGpu(r,e){const i=performance.now();this.ensureInitialized();const t=_e(e),n=this.gl,s=this.getShader("fused");this.canvas&&(this.canvas.width!==r.width||this.canvas.height!==r.height)&&(this.canvas.width=r.width,this.canvas.height=r.height,this.width=r.width,this.height=r.height);const o=this.uploadTexture(r),l=this.uploadFloatTexture(t.toneCurve?this.expandToRgba(t.toneCurve):new Float32Array(4*256),256),u=this.uploadFloatTexture(t.hueLuts?ge(t.hueLuts):new Float32Array(4*ie),ie);try{n.bindFramebuffer(n.FRAMEBUFFER,null),n.viewport(0,0,this.width,this.height),n.useProgram(s.program);const c=(b,p,x)=>{n.activeTexture(n.TEXTURE0+b),n.bindTexture(n.TEXTURE_2D,p);const f=s.uniforms.get(x);f&&n.uniform1i(f,b)};c(0,o,"u_texture"),c(1,l,"u_toneCurve"),c(2,u,"u_hueCurves");const h=(b,p)=>{const x=s.uniforms.get(b);x&&n.uniform1i(x,p?1:0)};h("u_useTone",!!t.toneCurve),h("u_useWheels",!!t.wheels),h("u_useHue",!!t.hueLuts);const m=t.wheels,v=(b,p)=>{const x=s.uniforms.get(b);x&&n.uniform3f(x,p.r,p.g,p.b)},y={r:0,g:0,b:0};v("u_shadows",m?.shadows??y),v("u_midtones",m?.midtones??y),v("u_highlights",m?.highlights??y);const w=(b,p)=>{const x=s.uniforms.get(b);x&&n.uniform1f(x,p)};w("u_shadowsLift",m?.shadowsLift??0),w("u_midtonesGamma",m&&m.midtonesGamma>0?m.midtonesGamma:1),w("u_highlightsGain",m?.highlightsGain??1),this.setupVertexAttributes(s),n.drawArrays(n.TRIANGLE_STRIP,0,4)}finally{n.deleteTexture(o),n.deleteTexture(l),n.deleteTexture(u)}return{image:await createImageBitmap(this.canvas),processingTime:performance.now()-i}}async applyFusedGradingCpu(r,e){const i=performance.now(),t=this.getCpuCtx(r.width,r.height);t.clearRect(0,0,r.width,r.height),t.drawImage(r,0,0);const n=t.getImageData(0,0,r.width,r.height);return Me(n.data,e),t.putImageData(n,0,0),{image:await createImageBitmap(this._cpuCanvas),processingTime:performance.now()-i}}async applyFusedGrading(r,e){try{return await this.applyFusedGradingGpu(r,e)}catch(i){return console.warn("Fused float grading fell back to the CPU path:",i),this.applyFusedGradingCpu(r,e)}}expandToRgba(r){const e=new Float32Array(r.length*4);for(let i=0;i<r.length;i++)e[i*4]=r[i];return e}uploadFloatTexture(r,e){const i=this.gl,t=i.createTexture();return i.bindTexture(i.TEXTURE_2D,t),i.pixelStorei(i.UNPACK_ALIGNMENT,1),i.texImage2D(i.TEXTURE_2D,0,i.RGBA32F,e,1,0,i.RGBA,i.FLOAT,r),i.texParameteri(i.TEXTURE_2D,i.TEXTURE_MIN_FILTER,i.NEAREST),i.texParameteri(i.TEXTURE_2D,i.TEXTURE_MAG_FILTER,i.NEAREST),i.texParameteri(i.TEXTURE_2D,i.TEXTURE_WRAP_S,i.CLAMP_TO_EDGE),i.texParameteri(i.TEXTURE_2D,i.TEXTURE_WRAP_T,i.CLAMP_TO_EDGE),t}async applyCurves(r,e){return this.applyCpuGrading(r,{curves:e})}getCpuCtx(r,e){if(!this._cpuCanvas||!this._cpuCtx||this._cpuCanvas.width!==r||this._cpuCanvas.height!==e){const i=this._cpuCanvas??new OffscreenCanvas(r,e);i.width=r,i.height=e;const t=i.getContext("2d",{willReadFrequently:!0});if(!t)throw new Error("Failed to acquire 2D context for CPU color grading");this._cpuCanvas=i,this._cpuCtx=t}return this._cpuCtx}applyCurvesToData(r,e){const i=this.buildCurveLUT(e.rgb),t=this.buildCurveLUT(e.red),n=this.buildCurveLUT(e.green),s=this.buildCurveLUT(e.blue);for(let o=0;o<r.length;o+=4){const l=t[r[o]],u=n[r[o+1]],g=s[r[o+2]];r[o]=i[l],r[o+1]=i[u],r[o+2]=i[g]}}applyCurve1dToData(r,e,i){const t=e.size-1;for(let n=0;n<r.length;n+=4)for(let s=0;s<3;s++){const o=r[n+s]/255;let l=(o-e.domainMin[s])/(e.domainMax[s]-e.domainMin[s]);l=l<0?0:l>1?1:l;const u=l*t,g=Math.min(Math.floor(u),t),c=Math.min(g+1,t),h=u-g,m=e.data[g*3+s]*(1-h)+e.data[c*3+s]*h;r[n+s]=Math.round((o*(1-i)+m*i)*255)}}applyLutToData(r,e){if(e.curve1d){this.applyCurve1dToData(r,e.curve1d,e.intensity);return}const i=e.size,t=e.floatData!==void 0&&e.floatData.length===i*i*i*3,n=t?e.floatData:e.data,s=t?1:1/255,o=e.intensity,l=1-o,u=i-1,g=i*3,c=i*i*3,h=new Int32Array(256),m=new Int32Array(256),v=new Int32Array(256),y=new Int32Array(256),w=new Int32Array(256),b=new Int32Array(256),p=new Float64Array(256),x=new Float64Array(256);for(let d=0;d<256;d++){const R=d/255,L=R*u,U=Math.floor(L),T=Math.min(U+1,u);p[d]=L-U,x[d]=R*l,h[d]=U*3,m[d]=T*3,v[d]=U*g,y[d]=T*g,w[d]=U*c,b[d]=T*c}const f=new Float64Array(n.length);for(let d=0;d<f.length;d++)f[d]=n[d]*s;let _=-1,C=-1,P=-1,S=0,z=0,A=0;for(let d=0;d<r.length;d+=4){const R=r[d],L=r[d+1],U=r[d+2];if(R===_&&L===C&&U===P){r[d]=S,r[d+1]=z,r[d+2]=A;continue}_=R,C=L,P=U;const T=p[R],D=p[L],k=p[U],E=1-T,M=1-D,$=1-k,W=w[U],q=b[U],N=v[L],O=y[L],X=h[R],H=m[R],Y=W+N+X,K=W+N+H,Z=W+O+X,J=W+O+H,Q=q+N+X,ee=q+N+H,te=q+O+X,re=q+O+H,Ee=((f[Y]*E+f[K]*T)*M+(f[Z]*E+f[J]*T)*D)*$+((f[Q]*E+f[ee]*T)*M+(f[te]*E+f[re]*T)*D)*k,Ce=((f[Y+1]*E+f[K+1]*T)*M+(f[Z+1]*E+f[J+1]*T)*D)*$+((f[Q+1]*E+f[ee+1]*T)*M+(f[te+1]*E+f[re+1]*T)*D)*k,Re=((f[Y+2]*E+f[K+2]*T)*M+(f[Z+2]*E+f[J+2]*T)*D)*$+((f[Q+2]*E+f[ee+2]*T)*M+(f[te+2]*E+f[re+2]*T)*D)*k;S=Math.round((x[R]+Ee*o)*255),z=Math.round((x[L]+Ce*o)*255),A=Math.round((x[U]+Re*o)*255),r[d]=S,r[d+1]=z,r[d+2]=A}}applyHslToData(r,e){for(let i=0;i<r.length;i+=4){const t=r[i]/255,n=r[i+1]/255,s=r[i+2]/255,o=this.rgbToHsl(t,n,s),l=Math.floor(o.h*8)%8;o.h=(o.h+e.hue[l]/360+1)%1,o.s=Math.max(0,Math.min(1,o.s+e.saturation[l])),o.l=Math.max(0,Math.min(1,o.l+e.luminance[l]));const u=this.hslToRgb(o.h,o.s,o.l);r[i]=Math.round(u.r*255),r[i+1]=Math.round(u.g*255),r[i+2]=Math.round(u.b*255)}}async applyCpuGradingToCanvas(r,e){const i=this.getCpuCtx(r.width,r.height);i.clearRect(0,0,r.width,r.height),i.drawImage(r,0,0);const t=i.getImageData(0,0,r.width,r.height),n=t.data;return e.tone&&Fe(n,e.tone),e.vignette&&!e.vignetteLast&&le(n,r.width,r.height,e.vignette),e.curves&&this.applyCurvesToData(n,e.curves),e.lut&&this.applyLutToData(n,e.lut),e.hsl&&this.applyHslToData(n,e.hsl),e.vignette&&e.vignetteLast&&le(n,r.width,r.height,e.vignette),i.putImageData(t,0,0),this._cpuCanvas}async applyCpuGrading(r,e){const i=performance.now(),t=await this.applyCpuGradingToCanvas(r,e);return{image:await createImageBitmap(t),processingTime:performance.now()-i}}buildCurveLUT(r){return B(r)}async applyLutGpu(r,e){const i=performance.now();this.ensureInitialized();const t=this.gl;if(!t.getExtension("EXT_color_buffer_float"))throw new Error("Float textures are unavailable");const n=ve(e.curve1d)?e.curve1d:null;if(!n&&!pe(e))throw new Error("LUT has no usable table");const s=this.getShader("lut");this.canvas&&(this.canvas.width!==r.width||this.canvas.height!==r.height)&&(this.canvas.width=r.width,this.canvas.height=r.height,this.width=r.width,this.height=r.height);const o=this.uploadTexture(r),l=e.size,u=t.createTexture(),g=this.uploadFloatTexture(n?xe(n):new Float32Array(4),n?n.size:1);try{t.bindTexture(t.TEXTURE_3D,u),t.pixelStorei(t.UNPACK_ALIGNMENT,1);const h=n?1:l,m=n?new Float32Array(4):be(Te(e),l*l*l);if(t.getError(),t.texImage3D(t.TEXTURE_3D,0,t.RGBA32F,h,h,h,0,t.RGBA,t.FLOAT,m),t.getError()!==t.NO_ERROR)throw new Error("The GPU rejected the float LUT texture");t.texParameteri(t.TEXTURE_3D,t.TEXTURE_MIN_FILTER,t.NEAREST),t.texParameteri(t.TEXTURE_3D,t.TEXTURE_MAG_FILTER,t.NEAREST),t.texParameteri(t.TEXTURE_3D,t.TEXTURE_WRAP_S,t.CLAMP_TO_EDGE),t.texParameteri(t.TEXTURE_3D,t.TEXTURE_WRAP_T,t.CLAMP_TO_EDGE),t.texParameteri(t.TEXTURE_3D,t.TEXTURE_WRAP_R,t.CLAMP_TO_EDGE),t.bindFramebuffer(t.FRAMEBUFFER,null),t.viewport(0,0,this.width,this.height),t.useProgram(s.program),t.activeTexture(t.TEXTURE0),t.bindTexture(t.TEXTURE_2D,o);const v=S=>s.uniforms.get(S),y=v("u_texture");y&&t.uniform1i(y,0),t.activeTexture(t.TEXTURE0+1),t.bindTexture(t.TEXTURE_3D,u);const w=v("u_lut");w&&t.uniform1i(w,1),t.activeTexture(t.TEXTURE0+2),t.bindTexture(t.TEXTURE_2D,g);const b=v("u_lutCurve");b&&t.uniform1i(b,2);const p=v("u_useCurve");p&&t.uniform1i(p,n?1:0);const x=v("u_lutSize");x&&t.uniform1f(x,h);const f=v("u_curveSize");f&&t.uniform1f(f,n?n.size:1);const _=v("u_domainMin");_&&t.uniform3f(_,n?.domainMin[0]??0,n?.domainMin[1]??0,n?.domainMin[2]??0);const C=v("u_domainMax");C&&t.uniform3f(C,n?.domainMax[0]??1,n?.domainMax[1]??1,n?.domainMax[2]??1);const P=v("u_intensity");P&&t.uniform1f(P,e.intensity),this.setupVertexAttributes(s),t.drawArrays(t.TRIANGLE_STRIP,0,4)}finally{t.deleteTexture(o),t.deleteTexture(u),t.deleteTexture(g)}return{image:await createImageBitmap(this.canvas),processingTime:performance.now()-i}}async applyLUT(r,e){try{return await this.applyLutGpu(r,e)}catch(i){return console.warn("LUT grading fell back to the CPU path:",i),this.applyCpuGrading(r,{lut:e})}}async applyHSL(r,e){return this.applyCpuGrading(r,{hsl:e})}rgbToHsl(r,e,i){const t=Math.max(r,e,i),n=Math.min(r,e,i),s=(t+n)/2;if(t===n)return{h:0,s:0,l:s};const o=t-n,l=s>.5?o/(2-t-n):o/(t+n);let u;return t===r?u=((e-i)/o+(e<i?6:0))/6:t===e?u=((i-r)/o+2)/6:u=((r-e)/o+4)/6,{h:u,s:l,l:s}}hslToRgb(r,e,i){if(e===0)return{r:i,g:i,b:i};const t=i<.5?i*(1+e):i+e-i*e,n=2*i-t,s=o=>(o<0&&(o+=1),o>1&&(o-=1),o<1/6?n+(t-n)*6*o:o<1/2?t:o<2/3?n+(t-n)*(2/3-o)*6:n);return{r:s(r+1/3),g:s(r),b:s(r-1/3)}}uploadTexture(r){const e=this.gl,i=e.createTexture();return e.bindTexture(e.TEXTURE_2D,i),e.texImage2D(e.TEXTURE_2D,0,e.RGBA,e.RGBA,e.UNSIGNED_BYTE,r),e.texParameteri(e.TEXTURE_2D,e.TEXTURE_MIN_FILTER,e.LINEAR),e.texParameteri(e.TEXTURE_2D,e.TEXTURE_MAG_FILTER,e.LINEAR),e.texParameteri(e.TEXTURE_2D,e.TEXTURE_WRAP_S,e.CLAMP_TO_EDGE),e.texParameteri(e.TEXTURE_2D,e.TEXTURE_WRAP_T,e.CLAMP_TO_EDGE),i}setupVertexAttributes(r){const e=this.gl,i=r.attributes.get("a_position");i!==void 0&&(e.bindBuffer(e.ARRAY_BUFFER,this.quadBuffer),e.enableVertexAttribArray(i),e.vertexAttribPointer(i,2,e.FLOAT,!1,0,0));const t=r.attributes.get("a_texCoord");t!==void 0&&(e.bindBuffer(e.ARRAY_BUFFER,this.texCoordBuffer),e.enableVertexAttribArray(t),e.vertexAttribPointer(t,2,e.FLOAT,!1,0,0))}ensureInitialized(){this.initialized||this.initialize()}dispose(){if(this.gl){for(const r of this.shaders.values())this.gl.deleteProgram(r.program);this.shaders.clear(),this.quadBuffer&&this.gl.deleteBuffer(this.quadBuffer),this.texCoordBuffer&&this.gl.deleteBuffer(this.texCoordBuffer),this.curveLUTTexture&&this.gl.deleteTexture(this.curveLUTTexture),De(this.gl)}this.canvas=null,this.gl=null,this._cpuCanvas=null,this._cpuCtx=null,this.initialized=!1}}const ye={"hsl-secondary":["hMin","hMax","hSoft","sMin","sMax","sSoft","lMin","lMax","lSoft","radius","denoise","invert","mShape","mCx","mCy","mHx","mHy","mFeather","mInvert","tempR","tempG","tempB","wheelR","wheelG","wheelB","contrast","saturation","sharpen","view"],"lumetri-creative":["lift","sharpen","vibrance","shR","shG","shB","hiR","hiG","hiB","pivot"],"lens-correction":["k1","k2","p1","p2","invScale","redScale","blueScale","vig"],dehaze:["amount","step","sky"],deflicker:["gr","gg","gb"],deband:["thr","radius","iters","amp"]},Ke={"hsl-secondary":"fs_hslsec","lumetri-creative":"fs_creative","lens-correction":"fs_lens",dehaze:"fs_dehaze",deflicker:"fs_deflicker",deband:"fs_deband"},ne=64,Ze=`
struct Params { v: array<vec4f, 16> };
@group(0) @binding(0) var<uniform> u: Params;
@group(0) @binding(1) var src: texture_2d<f32>;
@group(0) @binding(2) var smp: sampler;
@group(0) @binding(3) var tbl: texture_2d<f32>;
@group(0) @binding(4) var lut3: texture_3d<f32>;

@vertex fn vs(@builtin(vertex_index) i: u32) -> @builtin(position) vec4f {
  var p = array<vec2f, 3>(vec2f(-1.0, -1.0), vec2f(3.0, -1.0), vec2f(-1.0, 3.0));
  return vec4f(p[i], 0.0, 1.0);
}

fn U(i: u32) -> f32 { return u.v[i / 4u][i % 4u]; }
fn U3(i: u32) -> vec3f { return vec3f(U(i), U(i + 1u), U(i + 2u)); }
fn res() -> vec2f { return vec2f(textureDimensions(src)); }
fn gmod(x: f32, y: f32) -> f32 { return x - y * floor(x / y); }
fn q8(x: vec3f) -> vec3f { return floor(clamp(x, vec3f(0.0), vec3f(1.0)) * 255.0 + 0.5) / 255.0; }
fn luma(c: vec3f) -> f32 { return dot(c, vec3f(0.299, 0.587, 0.114)); }
fn sstep(e0: f32, e1: f32, x: f32) -> f32 {
  let t = clamp((x - e0) / (e1 - e0), 0.0, 1.0);
  return t * t * (3.0 - 2.0 * t);
}
// Texel at an integer pixel position, edge clamped.
fn fetchPx(p: vec2f) -> vec4f {
  let d = vec2i(textureDimensions(src));
  return textureLoad(src, clamp(vec2i(floor(p)), vec2i(0), d - vec2i(1)), 0);
}
// Bilinear at texel-centre coordinates (hardware edge clamp), like the GLSL fetchCont.
fn fetchCont(p: vec2f) -> vec4f { return textureSampleLevel(src, smp, (p + 0.5) / res(), 0.0); }
fn px(fc: vec4f) -> vec2f { return floor(fc.xy); }
fn outRgb(rgb: vec3f, a: f32) -> vec4f { return vec4f(q8(rgb), a); }

fn rgbToHsl01(c: vec3f) -> vec3f {
  let mx = max(max(c.r, c.g), c.b);
  let mn = min(min(c.r, c.g), c.b);
  let l = (mx + mn) / 2.0;
  if (mx == mn) { return vec3f(0.0, 0.0, l); }
  let d = mx - mn;
  var s = d / (mx + mn);
  if (l > 0.5) { s = d / (2.0 - mx - mn); }
  var h: f32;
  if (mx == c.r) { h = (c.g - c.b) / d + select(0.0, 6.0, c.g < c.b); }
  else if (mx == c.g) { h = (c.b - c.r) / d + 2.0; }
  else { h = (c.r - c.g) / d + 4.0; }
  return vec3f(h / 6.0, s, l);
}
fn hueCh(p: f32, q: f32, t0: f32) -> f32 {
  var t = t0;
  if (t < 0.0) { t += 1.0; }
  if (t > 1.0) { t -= 1.0; }
  if (t < 1.0 / 6.0) { return p + (q - p) * 6.0 * t; }
  if (t < 1.0 / 2.0) { return q; }
  if (t < 2.0 / 3.0) { return p + (q - p) * (2.0 / 3.0 - t) * 6.0; }
  return p;
}
fn hslToRgb01(hsl: vec3f) -> vec3f {
  if (hsl.y == 0.0) { return vec3f(hsl.z); }
  var q = hsl.z + hsl.y - hsl.z * hsl.y;
  if (hsl.z < 0.5) { q = hsl.z * (1.0 + hsl.y); }
  let p = 2.0 * hsl.z - q;
  return vec3f(hueCh(p, q, hsl.x + 1.0 / 3.0), hueCh(p, q, hsl.x), hueCh(p, q, hsl.x - 1.0 / 3.0));
}
`,Je=`
// ---- white balance: temperature then tint, each rounded to 8 bits like the two CPU passes -------------------------
@fragment fn fs_wb(@builtin(position) fc: vec4f) -> @location(0) vec4f {
  let s = textureLoad(src, vec2i(px(fc)), 0);
  var v = floor(s.rgb * 255.0 + 0.5);
  let t = U(0u) / 100.0;
  if (U(0u) != 0.0) {
    if (t > 0.0) {
      v = vec3f(min(255.0, v.r + t * 51.0), min(255.0, v.g + t * 25.5), max(0.0, v.b - t * 51.0));
    } else {
      v = vec3f(max(0.0, v.r + t * 51.0), max(0.0, v.g + t * 12.75), min(255.0, v.b - t * 51.0));
    }
    v = floor(v + 0.5);
  }
  let n = U(1u) / 100.0;
  if (U(1u) != 0.0) {
    v = vec3f(clamp(v.r + n * 25.5, 0.0, 255.0), clamp(v.g - n * 51.0, 0.0, 255.0), clamp(v.b + n * 25.5, 0.0, 255.0));
    v = floor(v + 0.5);
  }
  return vec4f(v / 255.0, s.a);
}

// ---- fused float pass: tone curve -> colour wheels -> hue curves; tbl row 0 = tone (r), row 1 = hue luts ---------
fn toneSample(x: f32) -> f32 {
  let position = clamp(x, 0.0, 1.0) * 255.0;
  let lower = floor(position);
  let fraction = position - lower;
  let i0 = i32(lower);
  let i1 = min(255, i0 + 1);
  let a = textureLoad(tbl, vec2i(i0, 0), 0).r;
  let b = textureLoad(tbl, vec2i(i1, 0), 0).r;
  return a + (b - a) * fraction;
}
fn hcFetch(i: i32) -> vec4f { return textureLoad(tbl, vec2i(i, 1), 0); }
fn hcSamplePeriodic(x: f32) -> vec4f {
  let wrapped = x - floor(x);
  let position = wrapped * 256.0;
  let lower = floor(position);
  let fraction = position - lower;
  let i0 = i32(lower) % 256;
  let i1 = (i0 + 1) % 256;
  return mix(hcFetch(i0), hcFetch(i1), fraction);
}
fn hcSampleClamped(x: f32) -> vec4f {
  let position = clamp(x, 0.0, 1.0) * 255.0;
  let lower = floor(position);
  let fraction = position - lower;
  let i0 = i32(lower);
  let i1 = min(255, i0 + 1);
  return mix(hcFetch(i0), hcFetch(i1), fraction);
}
fn applyHueCurves(rgb: vec3f) -> vec3f {
  let c = clamp(rgb, vec3f(0.0), vec3f(1.0));
  let lumaY = dot(c, vec3f(0.2126, 0.7152, 0.0722));
  let hsl = rgbToHsl01(c);
  let weight = smoothstep(0.0, 0.08, hsl.y);
  let byHue = hcSamplePeriodic(hsl.x);
  let byLuma = hcSampleClamped(lumaY);
  let satGain = (1.0 + (2.0 * byHue.r - 1.0) * weight) * (2.0 * byLuma.a);
  let nextHue = hsl.x + (byHue.g - 0.5) * 0.5 * weight;
  let nextSat = clamp(hsl.y * satGain, 0.0, 1.0);
  let nextLight = clamp(hsl.z + (byHue.b - 0.5) * 0.5 * weight, 0.0, 1.0);
  return hslToRgb01(vec3f(nextHue - floor(nextHue), nextSat, nextLight));
}
@fragment fn fs_fused(@builtin(position) fc: vec4f) -> @location(0) vec4f {
  let s = textureLoad(src, vec2i(px(fc)), 0);
  var rgb = s.rgb;
  if (U(0u) > 0.5) { rgb = vec3f(toneSample(rgb.r), toneSample(rgb.g), toneSample(rgb.b)); }
  if (U(1u) > 0.5) {
    let lm = dot(rgb, vec3f(0.299, 0.587, 0.114));
    let shadowWeight = 1.0 - smoothstep(0.0, 0.5, lm);
    let highlightWeight = smoothstep(0.5, 1.0, lm);
    let midtoneWeight = 1.0 - shadowWeight - highlightWeight;
    var w = rgb;
    w += U3(4u) * shadowWeight;
    w += U3(8u) * midtoneWeight;
    w += U3(12u) * highlightWeight;
    w += U(7u) * shadowWeight;
    w = pow(max(w, vec3f(0.0)), vec3f(1.0 / U(11u)));
    w = w * (1.0 + (U(15u) - 1.0) * highlightWeight);
    rgb = clamp(w, vec3f(0.0), vec3f(1.0));
  }
  if (U(2u) > 0.5) { rgb = applyHueCurves(rgb); }
  return outRgb(rgb, s.a);
}

// ---- version 1 Basic Correction: the 8-bit tone table (tbl row 0, r) ----------------------------------------------
@fragment fn fs_tone8(@builtin(position) fc: vec4f) -> @location(0) vec4f {
  let s = textureLoad(src, vec2i(px(fc)), 0);
  let v = vec3i(floor(s.rgb * 255.0 + 0.5));
  let o = vec3f(
    textureLoad(tbl, vec2i(v.r, 0), 0).r,
    textureLoad(tbl, vec2i(v.g, 0), 0).r,
    textureLoad(tbl, vec2i(v.b, 0), 0).r);
  return outRgb(o, s.a);
}

// ---- vignette on 8-bit values; v0 = (amount, midpoint, roundness, feather), v1 = (aspect, width, height) ---------
fn vignetteWeight(nx: f32, ny: f32, aspect: f32) -> f32 {
  let ellipse = length(vec2f(nx, ny)) / sqrt(2.0);
  let circle = length(vec2f(nx * aspect, ny)) / length(vec2f(aspect, 1.0));
  let rect = max(abs(nx), abs(ny));
  let roundness = clamp(U(2u), -1.0, 1.0);
  var dist = ellipse + (rect - ellipse) * -roundness;
  if (roundness >= 0.0) { dist = ellipse + (circle - ellipse) * roundness; }
  let midpoint = clamp(U(1u), 0.0, 1.0);
  let feather = clamp(U(3u), 0.0, 1.0);
  let edge0 = clamp(midpoint - feather * 0.5, 0.0, 1.0);
  let edge1 = max(edge0 + 1e-3, midpoint + feather * 0.5);
  return sstep(edge0, edge1, dist);
}
@fragment fn fs_vignette(@builtin(position) fc: vec4f) -> @location(0) vec4f {
  let p = px(fc);
  let s = textureLoad(src, vec2i(p), 0);
  let amount = clamp(U(0u), -1.0, 1.0);
  let nx = ((p.x + 0.5) / U(5u)) * 2.0 - 1.0;
  let ny = ((p.y + 0.5) / U(6u)) * 2.0 - 1.0;
  let weight = vignetteWeight(nx, ny, U(4u));
  if (weight == 0.0) { return s; }
  let v = floor(s.rgb * 255.0 + 0.5);
  var o: vec3f;
  if (amount < 0.0) {
    o = floor(v * (1.0 + amount * weight) + 0.5);
  } else {
    o = floor(v + (255.0 - v) * (amount * weight) + 0.5);
  }
  return vec4f(clamp(o, vec3f(0.0), vec3f(255.0)) / 255.0, s.a);
}

// ---- RGB curves: tbl row 0 = (red, green, blue, master) byte tables -------------------------------------------------
@fragment fn fs_curves(@builtin(position) fc: vec4f) -> @location(0) vec4f {
  let s = textureLoad(src, vec2i(px(fc)), 0);
  let v = vec3i(floor(s.rgb * 255.0 + 0.5));
  let r = textureLoad(tbl, vec2i(v.r, 0), 0).r;
  let g = textureLoad(tbl, vec2i(v.g, 0), 0).g;
  let b = textureLoad(tbl, vec2i(v.b, 0), 0).b;
  let mr = vec3i(floor(vec3f(r, g, b) * 255.0 + 0.5));
  return vec4f(
    textureLoad(tbl, vec2i(mr.x, 0), 0).a,
    textureLoad(tbl, vec2i(mr.y, 0), 0).a,
    textureLoad(tbl, vec2i(mr.z, 0), 0).a,
    s.a);
}

// ---- hue / sat / lum bands: v0..v1 hue (deg), v2..v3 saturation, v4..v5 luminance ---------------------------------
@fragment fn fs_hsl(@builtin(position) fc: vec4f) -> @location(0) vec4f {
  let s = textureLoad(src, vec2i(px(fc)), 0);
  let c = floor(s.rgb * 255.0 + 0.5) / 255.0;
  var hsl = rgbToHsl01(c);
  let idx = u32(floor(hsl.x * 8.0)) % 8u;
  hsl.x = gmod(hsl.x + U(idx) / 360.0 + 1.0, 1.0);
  hsl.y = clamp(hsl.y + U(8u + idx), 0.0, 1.0);
  hsl.z = clamp(hsl.z + U(16u + idx), 0.0, 1.0);
  return outRgb(hslToRgb01(hsl), s.a);
}

// ---- LUTs: v0 = (size, intensity); 3D table in lut3 (red fastest) ---------------------------------------------------
fn lutTexel(p: vec3i) -> vec3f { return textureLoad(lut3, p, 0).rgb; }
fn sampleLut3d(c: vec3f) -> vec3f {
  let m = U(0u) - 1.0;
  let idx = clamp(c, vec3f(0.0), vec3f(1.0)) * m;
  let f0 = floor(idx);
  let fr = idx - f0;
  let i0 = vec3i(f0);
  let i1 = min(i0 + vec3i(1), vec3i(i32(m)));
  let c00 = mix(lutTexel(vec3i(i0.x, i0.y, i0.z)), lutTexel(vec3i(i1.x, i0.y, i0.z)), fr.x);
  let c10 = mix(lutTexel(vec3i(i0.x, i1.y, i0.z)), lutTexel(vec3i(i1.x, i1.y, i0.z)), fr.x);
  let c01 = mix(lutTexel(vec3i(i0.x, i0.y, i1.z)), lutTexel(vec3i(i1.x, i0.y, i1.z)), fr.x);
  let c11 = mix(lutTexel(vec3i(i0.x, i1.y, i1.z)), lutTexel(vec3i(i1.x, i1.y, i1.z)), fr.x);
  return mix(mix(c00, c10, fr.y), mix(c01, c11, fr.y), fr.z);
}
@fragment fn fs_lut3(@builtin(position) fc: vec4f) -> @location(0) vec4f {
  let s = textureLoad(src, vec2i(px(fc)), 0);
  let c = floor(s.rgb * 255.0 + 0.5) / 255.0;
  let k = U(1u);
  return outRgb(c * (1.0 - k) + sampleLut3d(c) * k, s.a);
}
// Exact 1D per-channel curve over the file's domain (tbl row 0); v1 = domainMin, v2 = domainMax.
fn curveCh(v: f32, ch: u32, m: f32, dmin: f32, dmax: f32) -> f32 {
  let t = clamp((v - dmin) / (dmax - dmin), 0.0, 1.0);
  let p = t * m;
  let i0 = i32(min(floor(p), m));
  let i1 = min(i0 + 1, i32(m));
  let f = p - f32(i0);
  let a = textureLoad(tbl, vec2i(i0, 0), 0);
  let b = textureLoad(tbl, vec2i(i1, 0), 0);
  var x = a.r;
  var y = b.r;
  if (ch == 1u) { x = a.g; y = b.g; }
  if (ch == 2u) { x = a.b; y = b.b; }
  return x * (1.0 - f) + y * f;
}
@fragment fn fs_lut1(@builtin(position) fc: vec4f) -> @location(0) vec4f {
  let s = textureLoad(src, vec2i(px(fc)), 0);
  let c = floor(s.rgb * 255.0 + 0.5) / 255.0;
  let m = U(0u) - 1.0;
  let k = U(1u);
  let dmin = U3(4u);
  let dmax = U3(8u);
  let o = vec3f(curveCh(c.r, 0u, m, dmin.x, dmax.x), curveCh(c.g, 1u, m, dmin.y, dmax.y), curveCh(c.b, 2u, m, dmin.z, dmax.z));
  return outRgb(c * (1.0 - k) + o * k, s.a);
}
`,Qe=`
fn lumaOf(p: vec2f) -> f32 { return luma(fetchPx(p).rgb); }

// ---- HSL Secondary (qualifier + matte + correction) ----------------------------------------------------------------
fn hs_rgb2hsl(c: vec3f) -> vec3f {
  let mx = max(c.r, max(c.g, c.b));
  let mn = min(c.r, min(c.g, c.b));
  let l = (mx + mn) * 0.5;
  let d = mx - mn;
  var s = 0.0;
  var h = 0.0;
  if (d > 0.0) {
    s = d / (mx + mn);
    if (l > 0.5) { s = d / (2.0 - mx - mn); }
    if (mx == c.r) { h = gmod((c.g - c.b) / d, 6.0); }
    else if (mx == c.g) { h = (c.b - c.r) / d + 2.0; }
    else { h = (c.r - c.g) / d + 4.0; }
    h = h * 60.0;
  }
  return vec3f(h, s, l);
}
fn circDist(a: f32, b: f32) -> f32 { let d = abs(a - b); return min(d, 360.0 - d); }
fn linW(v: f32, lo: f32, hi: f32, soft: f32) -> f32 {
  if (v >= lo && v <= hi) { return 1.0; }
  if (soft <= 0.0) { return 0.0; }
  var d = v - hi;
  if (v < lo) { d = lo - v; }
  return clamp(1.0 - d / soft, 0.0, 1.0);
}
fn hueW(h: f32) -> f32 {
  let hMin = U(0u);
  let hMax = U(1u);
  let hSoft = U(2u);
  if (hMax - hMin >= 359.999) { return 1.0; }
  var inside = h >= hMin || h <= hMax;
  if (hMin <= hMax) { inside = h >= hMin && h <= hMax; }
  if (inside) { return 1.0; }
  if (hSoft <= 0.0) { return 0.0; }
  let d = min(circDist(h, hMin), circDist(h, hMax));
  return clamp(1.0 - d / hSoft, 0.0, 1.0);
}
fn rawAt(p: vec2f) -> f32 {
  let hsl = hs_rgb2hsl(fetchPx(p).rgb);
  return hueW(hsl.x) * linW(hsl.y, U(3u), U(4u), U(5u)) * linW(hsl.z, U(6u), U(7u), U(8u));
}
fn latOff(k: f32) -> f32 {
  let m = floor(abs(k) * U(9u) / 2.0 + 0.5);
  return select(m, -m, k < 0.0);
}
fn maskCover(p: vec2f) -> f32 {
  let c = vec2f(U(13u), U(14u)) * res();
  let h = vec2f(U(15u), U(16u)) * res();
  var cover = 0.0;
  if (h.x > 0.0 && h.y > 0.0) {
    var inside: f32;
    if (U(12u) > 1.5) {
      inside = min(h.x - abs(p.x - c.x), h.y - abs(p.y - c.y));
    } else {
      let q = length((p - c) / h);
      inside = (1.0 - q) * min(h.x, h.y);
    }
    let feather = U(17u);
    if (feather <= 0.0) { cover = select(0.0, 1.0, inside >= 0.0); }
    else { cover = clamp(0.5 + inside / feather, 0.0, 1.0); }
  }
  if (U(18u) > 0.5) { return 1.0 - cover; }
  return cover;
}
fn matteAt(p: vec2f) -> f32 {
  var m: f32;
  if (U(9u) > 0.0) {
    var sum = 0.0;
    for (var j: i32 = -2; j <= 2; j++) {
      for (var i: i32 = -2; i <= 2; i++) {
        sum += rawAt(p + vec2f(latOff(f32(i)), latOff(f32(j))));
      }
    }
    m = sum / 25.0;
    if (U(10u) > 0.0) {
      let lo = 0.45 * U(10u);
      m = smoothstep(lo, 1.0 - lo, m);
    }
  } else {
    m = rawAt(p);
  }
  if (U(11u) > 0.5) { m = 1.0 - m; }
  if (U(12u) > 0.5) { m = m * maskCover(p + 0.5); }
  return m;
}
@fragment fn fs_hslsec(@builtin(position) fc: vec4f) -> @location(0) vec4f {
  let p = px(fc);
  let s = fetchPx(p);
  let view = U(28u);
  if (view > 3.5) { return outRgb(s.rgb, s.a); }
  let m = matteAt(p);
  if (view > 0.5) {
    var o: vec3f;
    if (view < 1.5) { o = s.rgb * 0.5 * (1.0 - m * 0.7) + vec3f(1.0, 0.2, 0.4) * m * 0.7; }
    else if (view < 2.5) { o = vec3f(m); }
    else { o = vec3f(select(0.0, 1.0, m >= 0.5)); }
    return outRgb(o, s.a);
  }
  var c = s.rgb + vec3f(U(19u) + U(22u), U(20u) + U(23u), U(21u) + U(24u));
  c = (c - 0.5) * U(25u) + 0.5;
  let y = luma(c);
  c = vec3f(y) + (c - vec3f(y)) * U(26u);
  if (U(27u) > 0.0) {
    var acc = vec3f(0.0);
    for (var dy: i32 = -1; dy <= 1; dy++) {
      for (var dx: i32 = -1; dx <= 1; dx++) {
        acc += fetchPx(p + vec2f(f32(dx), f32(dy))).rgb;
      }
    }
    c += U(27u) * (s.rgb - acc / 9.0);
  }
  c = clamp(c, vec3f(0.0), vec3f(1.0));
  return outRgb(mix(s.rgb, c, m), s.a);
}

// ---- Lumetri Creative: lift, sharpen, vibrance, shadow / highlight tint --------------------------------------------
fn hueDeg(c: vec3f) -> f32 {
  let mx = max(c.r, max(c.g, c.b));
  let mn = min(c.r, min(c.g, c.b));
  let d = mx - mn;
  if (d <= 0.0) { return 0.0; }
  var h: f32;
  if (mx == c.r) {
    h = (c.g - c.b) / d;
    if (h < 0.0) { h += 6.0; }
  } else if (mx == c.g) { h = (c.b - c.r) / d + 2.0; }
  else { h = (c.r - c.g) / d + 4.0; }
  return h * 60.0;
}
fn skinWeight(h: f32) -> f32 {
  let dh = abs(gmod(gmod(h - 25.0 + 180.0, 360.0) + 360.0, 360.0) - 180.0);
  return 1.0 - sstep(20.0, 50.0, dh);
}
@fragment fn fs_creative(@builtin(position) fc: vec4f) -> @location(0) vec4f {
  let p = px(fc);
  let s = fetchPx(p);
  var c = s.rgb;
  let lift = U(0u);
  let sharpen = U(1u);
  let vibrance = U(2u);
  if (sharpen > 0.0) {
    var blur = 0.0;
    for (var j: i32 = -1; j <= 1; j++) {
      for (var i: i32 = -1; i <= 1; i++) {
        let w = select(1.0, 2.0, i == 0) * select(1.0, 2.0, j == 0);
        blur += lumaOf(p + vec2f(f32(i), f32(j))) * w;
      }
    }
    blur = blur / 16.0;
    c = clamp(c + sharpen * (luma(c) - blur), vec3f(0.0), vec3f(1.0));
  }
  if (lift > 0.0) { c = vec3f(lift) + c * (1.0 - lift); }
  if (vibrance != 0.0) {
    let mx = max(c.r, max(c.g, c.b));
    let mn = min(c.r, min(c.g, c.b));
    var sat = 0.0;
    if (mx > 0.0) { sat = (mx - mn) / mx; }
    let protect = 1.0 - 0.8 * skinWeight(hueDeg(c));
    var kk = vibrance * sat;
    if (vibrance > 0.0) { kk = vibrance * (1.0 - sat); }
    let k = 1.0 + kk * protect;
    let y = luma(c);
    c = vec3f(y) + (c - vec3f(y)) * k;
  }
  let sh = U3(3u);
  let hi = U3(6u);
  if (any(sh != vec3f(0.0)) || any(hi != vec3f(0.0))) {
    let y = clamp(luma(c), 0.0, 1.0);
    let ws = 1.0 - sstep(0.0, U(9u), y);
    let wh = sstep(U(9u), 1.0, y);
    c = c + sh * ws + hi * wh;
  }
  return outRgb(c, s.a);
}

// ---- Lens correction -----------------------------------------------------------------------------------------------
@fragment fn fs_lens(@builtin(position) fc: vec4f) -> @location(0) vec4f {
  let r = res();
  let hf = r * 0.5;
  let norm = length(r) * 0.5;
  let q = ((px(fc) + 0.5 - hf) / norm) * U(4u);
  let r2 = dot(q, q);
  let k1 = U(0u);
  let k2 = U(1u);
  let p1 = U(2u);
  let p2 = U(3u);
  let radial = 1.0 + k1 * r2 + k2 * r2 * r2;
  let d = vec2f(
    q.x * radial + 2.0 * p1 * q.x * q.y + p2 * (r2 + 2.0 * q.x * q.x),
    q.y * radial + p1 * (r2 + 2.0 * q.y * q.y) + 2.0 * p2 * q.x * q.y);
  let g = fetchCont(hf + d * norm - 0.5);
  let rr = fetchCont(hf + d * (norm * U(5u)) - 0.5).r;
  let bb = fetchCont(hf + d * (norm * U(6u)) - 0.5).b;
  let gain = 1.0 + U(7u) * dot(d, d);
  return outRgb(vec3f(rr, g.g, bb) * gain, g.a);
}

// ---- Repair: Dehaze ------------------------------------------------------------------------------------------------
@fragment fn fs_dehaze(@builtin(position) fc: vec4f) -> @location(0) vec4f {
  let p = px(fc);
  let s = fetchPx(p);
  let amount = U(0u);
  let stepPx = U(1u);
  let sky = U(2u);
  if (amount == 0.0) { return outRgb(s.rgb, s.a); }
  let r = res();
  var best = -1.0;
  var light = vec3f(1.0);
  for (var j: i32 = 0; j < 8; j++) {
    for (var i: i32 = 0; i < 8; i++) {
      let q = min(floor((vec2f(f32(i), f32(j)) + 0.5) / 8.0 * r), r - 1.0);
      let c = fetchPx(q).rgb;
      let m = min(c.r, min(c.g, c.b));
      if (m > best) { best = m; light = c; }
    }
  }
  light = max(light, vec3f(0.55));
  if (amount < 0.0) {
    let h = -amount * 0.6;
    return outRgb(s.rgb * (1.0 - h) + light * h, s.a);
  }
  let omega = 0.95 * amount;
  var mn = 1.0;
  var sum = 0.0;
  for (var j: i32 = -2; j <= 2; j++) {
    for (var i: i32 = -2; i <= 2; i++) {
      let off = floor(vec2f(f32(i), f32(j)) * stepPx + 0.5);
      let c = fetchPx(p + off).rgb / light;
      let v = min(c.r, min(c.g, c.b));
      mn = min(mn, v);
      sum += v;
    }
  }
  let d = clamp(mn + (sum / 25.0 - mn) * 0.35, 0.0, 1.0);
  var t = max(1.0 - omega * d, 0.25);
  t = t + (1.0 - t) * (sky * sstep(0.8, 0.98, d));
  return outRgb((s.rgb - light) / t + light, s.a);
}

// ---- Repair: Deflicker (per-channel gain; the gains are measured on the CPU from a thumbnail) -----------------------
@fragment fn fs_deflicker(@builtin(position) fc: vec4f) -> @location(0) vec4f {
  let c = textureLoad(src, vec2i(px(fc)), 0);
  return outRgb(c.rgb * U3(0u), c.a);
}

// ---- Repair: Deband -------------------------------------------------------------------------------------------------
fn hashU(a: i32, b: i32, c: i32) -> f32 {
  var h = u32(a) * 374761393u + u32(b) * 668265263u;
  h += u32(c) * 2147483647u;
  h = (h ^ (h >> 13u)) * 1274126177u;
  h ^= (h >> 16u);
  return f32(h) / 4294967296.0;
}
@fragment fn fs_deband(@builtin(position) fc: vec4f) -> @location(0) vec4f {
  let p = px(fc);
  let s = fetchPx(p);
  var c = s.rgb;
  let ix = i32(p.x);
  let iy = i32(p.y);
  let thr = U(0u);
  let radius = U(1u);
  let iters = U(2u);
  let amp = U(3u);
  if (thr > 0.0) {
    for (var it: i32 = 1; it <= 4; it++) {
      if (f32(it) > iters) { break; }
      let theta = hashU(ix, iy, 2 * it) * 6.283185307179586;
      let rho = max(1.0, radius * (f32(it) / iters) * (0.5 + 0.5 * hashU(ix, iy, 2 * it + 1)));
      let d = vec2f(cos(theta), sin(theta)) * rho;
      let e = vec2f(-d.y, d.x);
      let t0 = fetchPx(floor(p + d + 0.5)).rgb;
      let t1 = fetchPx(floor(p - d + 0.5)).rgb;
      let t2 = fetchPx(floor(p + e + 0.5)).rgb;
      let t3 = fetchPx(floor(p - e + 0.5)).rgb;
      let m = max(max(abs(t0 - c), abs(t1 - c)), max(abs(t2 - c), abs(t3 - c)));
      if (max(m.r, max(m.g, m.b)) < thr) { c = (t0 + t1 + t2 + t3) * 0.25; }
    }
  }
  if (amp > 0.0) { c = c + (hashU(ix, iy, 977) * 2.0 - 1.0) * amp; }
  return outRgb(c, s.a);
}

// ---- Present: straight 8-bit rgba -> premultiplied canvas ----------------------------------------------------------
@fragment fn fs_present(@builtin(position) fc: vec4f) -> @location(0) vec4f {
  let s = textureLoad(src, vec2i(px(fc)), 0);
  return vec4f(s.rgb * s.a, s.a);
}
`,et=Ze+Je+Qe,se=32,tt=Object.keys(ye);function rt(a){return tt.includes(a)}function I(a,r){return typeof a=="number"&&Number.isFinite(a)?a:r}const ue=new WeakMap;let it=1;function nt(a){let r=ue.get(a);return r===void 0&&(r=it++,ue.set(a,r)),r}function G(a){const r=new Array(ne).fill(0);for(let e=0;e<a.length&&e<ne;e++)r[e]=a[e];return r}function we(a,r){return{key:`${r?"tone8":"tone"}:${a.exposure},${a.contrast},${a.highlights},${a.shadows},${a.whites},${a.blacks}`,width:V,height:1,build(){const e=new Float32Array(V*4),i=r?ze(a):Be(a);for(let t=0;t<V;t++)e[t*4]=r?i[t]/255:i[t];return e}}}function st(a){const r=e=>e.map(i=>`${i.x},${i.y}`).join(";");return{key:`curves:${r(a.red)}|${r(a.green)}|${r(a.blue)}|${r(a.rgb)}`,width:256,height:1,build(){const e=B(a.red),i=B(a.green),t=B(a.blue),n=B(a.rgb),s=new Float32Array(256*4);for(let o=0;o<256;o++)s[o*4]=e[o]/255,s[o*4+1]=i[o]/255,s[o*4+2]=t[o]/255,s[o*4+3]=n[o]/255;return s}}}function ce(a,r){const e=_e(a);if(!e.toneCurve&&!e.wheels&&!e.hueLuts)return null;const i=e.wheels,t=new Array(16).fill(0);t[0]=e.toneCurve?1:0,t[1]=i?1:0,t[2]=e.hueLuts?1:0,i&&(t[4]=i.shadows.r,t[5]=i.shadows.g,t[6]=i.shadows.b,t[7]=i.shadowsLift,t[8]=i.midtones.r,t[9]=i.midtones.g,t[10]=i.midtones.b,t[11]=i.midtonesGamma>0?i.midtonesGamma:1,t[12]=i.highlights.r,t[13]=i.highlights.g,t[14]=i.highlights.b,t[15]=i.highlightsGain);const n=a.tone&&e.toneCurve?we(a.tone,!1).key:"none",s=a.hueCurves&&e.hueLuts?JSON.stringify(a.hueCurves):"none",o={key:`fused:${n}|${s}`,width:Math.max(V,ie),height:2,build(){const l=new Float32Array(2048);if(e.toneCurve)for(let u=0;u<256;u++)l[u*4]=e.toneCurve[u];return e.hueLuts&&l.set(ge(e.hueLuts),256*4),l}};return{entry:"fs_fused",uniforms:G(t),table:o,label:r}}function fe(a,r){if(!pe(a))return null;const e=a.intensity;if(ve(a.curve1d)){const t=a.curve1d,n=[t.size,e,0,0,...t.domainMin,0,...t.domainMax,0];return{entry:"fs_lut1",uniforms:G(n),table:{key:`lut1d:${nt(t)}`,width:t.size,height:1,build:()=>xe(t)},label:r}}const i=a.size;return{entry:"fs_lut3",uniforms:G([i,e]),lut3:{source:a,size:i,build:()=>be(Te(a),i*i*i)},label:r}}function ot(a){const r=new Array(24).fill(0);for(let e=0;e<8;e++)r[e]=I(a.hue[e],0),r[8+e]=I(a.saturation[e],0),r[16+e]=I(a.luminance[e],0);return{entry:"fs_hsl",uniforms:G(r),label:"hsl"}}function he(a,r,e){return{entry:"fs_vignette",uniforms:G([a.amount,a.midpoint,a.roundness,a.feather,r/e,r,e]),label:"vignette"}}function me(a){const r=I(a.temperature,0),e=I(a.tint,0);return r===0&&e===0?null:{entry:"fs_wb",uniforms:G([r,e]),label:"white-balance"}}function at(a,r,e){if(Pe(a))return[];const i=Ie(a),t=[],n=o=>{o&&t.push(o)};if(i.inputLut){const o=fe(i.inputLut,"input-lut");if(!o)return null;t.push(o)}i.whiteBalanceFirst&&n(me(a)),i.legacyWheels&&n(ce({wheels:i.legacyWheels},"wheels")),i.fused&&n(ce(i.fused,"fused"));const s=i.cpu;if(s){if(s.tone&&t.push({entry:"fs_tone8",uniforms:G([]),table:we(s.tone,!0),label:"tone"}),s.vignette&&!s.vignetteLast&&t.push(he(s.vignette,r,e)),s.curves&&t.push({entry:"fs_curves",uniforms:G([]),table:st(s.curves),label:"curves"}),s.lut){const o=fe(s.lut,"lut");if(!o)return null;t.push(o)}s.hsl&&t.push(ot(s.hsl)),s.vignette&&s.vignetteLast&&t.push(he(s.vignette,r,e))}return i.whiteBalanceFirst||n(me(a)),t}function lt(a,r){const e=a.type;if(!We(e)||!rt(e))return"unsupported";if(qe(e,a.params))return null;const i=Ne(e,a.params,r),n=ye[e].map(s=>I(i[s],0));return{entry:Ke[e],uniforms:G(n),label:e}}function xt(a,r,e,i){if(e<=0||i<=0)return null;const t=[];for(const n of a){if(!n.enabled||ke(n.type))continue;const s=lt(n,i);if(s==="unsupported")return null;s&&t.push(s)}if(r){const n=at(r,e,i);if(!n)return null;t.push(...n)}return t.length>se?null:{passes:t}}const oe="rgba8unorm",F=256,ut=48,ct=4;function Ue(){return typeof navigator<"u"&&typeof navigator.gpu<"u"&&navigator.gpu!==null&&typeof OffscreenCanvas<"u"}let j=null;async function ft(){if(!Ue())return null;try{const a=await Le();if(!a||Ge(a))return null;const r=await a.requestDevice(),e=r.createShaderModule({code:et}),i=r.createBindGroupLayout({entries:[{binding:0,visibility:GPUShaderStage.VERTEX|GPUShaderStage.FRAGMENT,buffer:{type:"uniform",hasDynamicOffset:!0}},{binding:1,visibility:GPUShaderStage.FRAGMENT,texture:{sampleType:"float"}},{binding:2,visibility:GPUShaderStage.FRAGMENT,sampler:{type:"filtering"}},{binding:3,visibility:GPUShaderStage.FRAGMENT,texture:{sampleType:"unfilterable-float"}},{binding:4,visibility:GPUShaderStage.FRAGMENT,texture:{sampleType:"unfilterable-float",viewDimension:"3d"}}]}),t=r.createTexture({size:[1,1],format:"rgba32float",usage:GPUTextureUsage.TEXTURE_BINDING|GPUTextureUsage.COPY_DST}),n=r.createTexture({size:[1,1,1],dimension:"3d",format:"rgba32float",usage:GPUTextureUsage.TEXTURE_BINDING|GPUTextureUsage.COPY_DST}),s={device:r,module:e,layout:i,pipelineLayout:r.createPipelineLayout({bindGroupLayouts:[i]}),sampler:r.createSampler({magFilter:"linear",minFilter:"linear",addressModeU:"clamp-to-edge",addressModeV:"clamp-to-edge"}),dummyTable:t,dummyLut3:n,pipelines:new Map,pending:new Map,usable:!0},o=l=>{s.usable&&console.warn(`[GpuGradeChain] disabled, clips fall back to the Canvas2D grade: ${l}`),s.usable=!1};return r.lost.then(l=>{o(`device lost (${l.reason}) ${l.message}`),j=null}),r.addEventListener("uncapturederror",l=>{o(String(l.error?.message??"uncaptured error"))}),s}catch{return null}}function ae(){return j??=ft().then(a=>(a||(j=null),a)),j}async function bt(){const a=await ae();return a?.usable?a.device:null}async function de(a,r){const e=a.pipelines.get(r);if(e)return e;const i=a.pending.get(r);if(i)return i;const t=(async()=>{try{const n=await a.device.createRenderPipelineAsync({layout:a.pipelineLayout,vertex:{module:a.module,entryPoint:"vs"},fragment:{module:a.module,entryPoint:r,targets:[{format:oe}]},primitive:{topology:"triangle-list"}});return a.pipelines.set(r,n),n}catch(n){return console.warn(`[GpuGradeChain] pipeline ${r} failed to build`,n),null}finally{a.pending.delete(r)}})();return a.pending.set(r,t),t}class Tt{targets=null;canvas=null;context=null;uniformBuffer=null;uniformBufferDevice=null;uniformData=new Float32Array(F/4*(se+1));tables=new Map;lut3=new Map;disposed=!1;totalCpuMs=0;broken=!1;stats={frames:0,fallbacks:0,passes:0,readbacks:0,lastCpuMs:0,meanCpuMs:0};static isSupported(){return Ue()}async warmUp(r){const e=await ae();if(!e?.usable)return!1;const i=new Set(r.passes.map(n=>n.entry));return i.add("fs_present"),(await Promise.all([...i].map(n=>de(e,n)))).every(n=>n!==null)}async run(r,e){if(this.disposed||e.passes.length===0)return null;const i=await this.tryRun(r,e);return i||this.stats.fallbacks++,i}async tryRun(r,e){const i=await ae();if(!i?.usable||this.disposed)return this.broken=!0,null;const{device:t}=i,n=r.width,s=r.height;if(n<=0||s<=0||n>t.limits.maxTextureDimension2D||s>t.limits.maxTextureDimension2D)return null;const o=[...new Set([...e.passes.map(c=>c.entry),"fs_present"])],l=await Promise.all(o.map(c=>de(i,c)));if(l.some(c=>c===null)||!i.usable||this.disposed)return this.broken=!0,null;const u=new Map(o.map((c,h)=>[c,l[h]])),g=performance.now();try{const c=this.ensureTargets(t,n,s),h=this.ensureCanvas(t,n,s);if(!h||!this.canvas)return this.broken=!0,null;const m=this.ensureUniformBuffer(t);t.queue.copyExternalImageToTexture({source:r},{texture:c.source,premultipliedAlpha:!1},[n,s]),this.uniformData.fill(0);const v=e.passes.length;e.passes.forEach((_,C)=>this.uniformData.set(_.uniforms.slice(0,ne),C*F/4)),t.queue.writeBuffer(m,0,this.uniformData,0,(v+1)*F/4);const y=t.createCommandEncoder();let w=c.source,b=c.ping;const p=(_,C,P)=>{const S=_?_.entry:"fs_present",z=t.createBindGroup({layout:i.layout,entries:[{binding:0,resource:{buffer:m,offset:0,size:F}},{binding:1,resource:w.createView()},{binding:2,resource:i.sampler},{binding:3,resource:this.tableView(i,_?.table)},{binding:4,resource:this.lut3View(i,_)}]}),A=y.beginRenderPass({colorAttachments:[{view:P.createView(),loadOp:"clear",clearValue:{r:0,g:0,b:0,a:0},storeOp:"store"}]});A.setPipeline(u.get(S)),A.setBindGroup(0,z,[C*F]),A.draw(3),A.end()};e.passes.forEach((_,C)=>{p(_,C,b),w=b,b=b===c.ping?c.pong:c.ping}),p(null,v,h.getCurrentTexture()),t.queue.submit([y.finish()]);const x=this.detach(),f=performance.now()-g;return this.stats.frames++,this.stats.passes+=e.passes.length+1,this.stats.lastCpuMs=f,this.totalCpuMs+=f,this.stats.meanCpuMs=this.totalCpuMs/this.stats.frames,x}catch(c){return console.warn("[GpuGradeChain] frame failed, using the Canvas2D grade",c),this.broken=!0,null}}detach(){return this.canvas.transferToImageBitmap()}ensureTargets(r,e,i){const t=this.targets;if(t&&t.width===e&&t.height===i)return t;this.destroyTargets();const n=s=>r.createTexture({size:[e,i],format:oe,usage:GPUTextureUsage.TEXTURE_BINDING|GPUTextureUsage.RENDER_ATTACHMENT|s});return this.targets={width:e,height:i,source:n(GPUTextureUsage.COPY_DST),ping:n(0),pong:n(0)},this.targets}ensureCanvas(r,e,i){if(this.canvas||(this.canvas=new OffscreenCanvas(e,i),this.context=null),(this.canvas.width!==e||this.canvas.height!==i)&&(this.canvas.width=e,this.canvas.height=i),!this.context){const n=this.canvas.getContext("webgpu");if(!n)return null;n.configure({device:r,format:oe,alphaMode:"premultiplied",usage:GPUTextureUsage.RENDER_ATTACHMENT}),this.context=n}return this.context}ensureUniformBuffer(r){return(!this.uniformBuffer||this.uniformBufferDevice!==r)&&(this.uniformBuffer?.destroy(),this.uniformBuffer=r.createBuffer({size:F*(se+1),usage:GPUBufferUsage.UNIFORM|GPUBufferUsage.COPY_DST}),this.uniformBufferDevice=r),this.uniformBuffer}tableView(r,e){if(!e)return r.dummyTable.createView();let i=this.tables.get(e.key);if(i)this.tables.delete(e.key);else if(i=r.device.createTexture({size:[e.width,e.height],format:"rgba32float",usage:GPUTextureUsage.TEXTURE_BINDING|GPUTextureUsage.COPY_DST}),r.device.queue.writeTexture({texture:i},e.build(),{bytesPerRow:e.width*16,rowsPerImage:e.height},[e.width,e.height]),this.tables.size>=ut){const t=this.tables.keys().next().value;this.tables.get(t)?.destroy(),this.tables.delete(t)}return this.tables.set(e.key,i),i.createView()}lut3View(r,e){const i=e?.lut3;if(!i)return r.dummyLut3.createView({dimension:"3d"});let t=this.lut3.get(i.source);if(t)this.lut3.delete(i.source);else{const n=i.size;if(t=r.device.createTexture({size:[n,n,n],dimension:"3d",format:"rgba32float",usage:GPUTextureUsage.TEXTURE_BINDING|GPUTextureUsage.COPY_DST}),r.device.queue.writeTexture({texture:t},i.build(),{bytesPerRow:n*16,rowsPerImage:n},[n,n,n]),this.lut3.size>=ct){const s=this.lut3.keys().next().value;this.lut3.get(s)?.destroy(),this.lut3.delete(s)}}return this.lut3.set(i.source,t),t.createView({dimension:"3d"})}destroyTargets(){this.targets&&(this.targets.source.destroy(),this.targets.ping.destroy(),this.targets.pong.destroy(),this.targets=null)}dispose(){this.disposed=!0,this.destroyTargets();for(const r of this.tables.values())r.destroy();for(const r of this.lut3.values())r.destroy();this.tables.clear(),this.lut3.clear(),this.uniformBuffer?.destroy(),this.uniformBuffer=null,this.context=null,this.canvas=null}}export{pt as C,Tt as G,je as L,B as b,bt as g,Ue as i,xt as p};
