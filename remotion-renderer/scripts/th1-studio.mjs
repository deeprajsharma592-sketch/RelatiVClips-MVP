import * as T from "three";
import {RoomEnvironment} from "three/addons/environments/RoomEnvironment.js";
import {RoundedBoxGeometry} from "three/addons/geometries/RoundedBoxGeometry.js";

const renderer=new T.WebGLRenderer({antialias:true,alpha:true,preserveDrawingBuffer:true});
renderer.setSize(640,640);
const camera=new T.OrthographicCamera(-2,2,2,-2,.1,70);
camera.position.z=12;
const scene=new T.Scene();
scene.environment=new T.PMREMGenerator(renderer).fromScene(new RoomEnvironment(),.04).texture;
scene.environmentIntensity=.72;
function light(x,y,z,power,color){
  const lamp=new T.DirectionalLight(color,power);
  lamp.position.set(x,y,z);scene.add(lamp);
}
light(-4,7,4,2.1,0xfffbf6);
light(5,3,-5,3.2,0xdfeaff);
light(1,-5,0,.44,0xffd9c7);
const mat=(color,metalness=.08,roughness=.32)=>new T.MeshStandardMaterial({color,metalness,roughness});
const red=mat(0xd90823,.22,.23),wine=mat(0x7b081a),ink=mat(0x222530,.32),silver=mat(0xd5dbe4,.9,.2),
  paper=mat(0xfff9ed,0,.68),grey=mat(0x8b909a),white=mat(0xffffff),pink=mat(0xf25768,.09,.34);
let group;
function add(geo,m,x=0,y=0,z=0){
  const obj=new T.Mesh(geo,m);obj.position.set(x,y,z);group.add(obj);return obj;
}
const box=(w,h,d,r,m,...pos)=>add(new RoundedBoxGeometry(w,h,d,4,r),m,...pos);
const pipe=(points,r,m)=>add(new T.TubeGeometry(new T.CatmullRomCurve3(points.map(v=>new T.Vector3(...v))),64,r,14,false),m);
const ball=(x,y,z,w,h,d,m)=>{const b=add(new T.SphereGeometry(1,36,24),m,x,y,z);b.scale.set(w,h,d);return b};
function face(points,depth,bevel,m,z=0){
 const path=new T.Shape();points.forEach(([x,y],i)=>i?path.lineTo(x,y):path.moveTo(x,y));path.closePath();
 return add(new T.ExtrudeGeometry(path,{depth,bevelThickness:bevel,bevelSize:bevel,bevelSegments:6}),m,0,0,z);
}
const make={
 paper(){
  box(2.05,2.65,.22,.1,red,0,0,-.14);
  for(let i=0;i<4;i++)box(1.93,2.5,.055,.027,i%2?paper:grey,0,-.01,.07*i).rotation.z=.024*(3-i);
  box(1.02,.31,.15,.073,silver,0,1.16,.3);
  box(.62,.17,.11,.05,ink,0,1.31,.29);
  box(.94,.12,.04,.02,ink,-.23,.73,.26);
  for(let j=0;j<4;j++){
   const y=.34-.4*j;
   box(.19,.19,.04,.02,j===3?grey:red,-.61,y,.26);
   box(j===2?.72:1,.075,.035,.017,grey,j===2?-.028:.115,y,.26);
  }
  ball(.76,-.84,.35,.48,.48,.17,red);
  pipe([[.48,-.84,.54],[.69,-1,.55],[1.02,-.65,.54]],.053,white);
 },
 phone(){
  pipe([[-1.15,-.46,0],[-.89,.14,0],[0,.32,0],[.89,.14,0],[1.15,-.46,0]],.264,red);
  for(const s of [-1,1]){
   box(.78,.75,.88,.29,red,s*1.12,-.26,0).rotation.z=s*.27;
   box(.85,.2,.92,.09,wine,s*1.04,-.61,0).rotation.z=s*.27;
   box(.86,.13,.94,.06,red,s*1.02,-.69,0).rotation.z=s*.27;
   for(let j=0;j<3;j++)box(.054,.23,.044,.02,wine,s*1.13+.115*(j-1),-.22,.436).rotation.z=s*.27;
  }
  for(let j=0;j<2;j++) pipe([[-.28-j*.18,.88+j*.23,0],[0,.96+j*.26,0],[.28+j*.18,.88+j*.23,0]],.06,ink);
 },
 brain(){
  for(const s of [-1,1]){
   ball(.52*s,0,-.07,.63,1.31,.58,wine);
   for(const [x,y,w,h] of [[.45,.92,.43,.49],[.85,.59,.47,.51],[.99,.06,.49,.54],[.89,-.52,.43,.51],[.49,-.94,.47,.46]])
    ball(s*x,y,0,w,h,.51,pink);
   for(const line of [[[.31,1.07],[.57,.93],[.54,.6],[.29,.41],[.31,.13],[.68,.05],[.89,.27],[1.1,.18]],
     [[.97,.77],[1.04,.6]],[[1.15,-.29],[.91,-.42],[.59,-.39],[.31,-.53],[.32,-.9],[.54,-1.1]],[[.84,-.82],[.77,-.78]]]){
     const pts=line.map(([x,y])=>[x*s,y,.51]);
     pipe(pts,.204,pink);for(const p of [pts[0],pts.at(-1)])ball(...p,.204,.204,.204,pink);
   }
  }
 },
 ledger(){
  box(2.16,2.78,.52,.11,wine);
  box(2.13,2.64,.36,.06,paper,.07,0,.03);
  box(2.16,2.78,.13,.065,red,0,0,.26);
  box(.32,2.78,.63,.14,red,-.94,0,.02);
  box(1.13,.77,.04,.02,paper,.09,.29,.35);
  for(let i=0;i<3;i++)box(.7,.06,.02,.01,ink,.09,.48-i*.18,.385);
  box(.11,2.79,.69,.04,wine,.85,0,0);
 },
 shield(){
  const pts=[[0,1.4],[1.15,.95],[1.1,-.32],[.9,-.76],[.55,-1.1],[0,-1.47],[-.55,-1.1],[-.9,-.76],[-1.1,-.32],[-1.15,.95]];
  face(pts,.25,.09,silver);face(pts.map(p=>p.map(v=>v*.85)),.08,.06,red,.36);
  pipe([[-.59,0,.56],[-.15,-.4,.56],[.65,.49,.56]],.112,white);
 },
 voice(){
  for(const s of [-1,1])for(let i=0;i<3;i++)box(.2,[.53,1,.5][i],.22,.1,red,s*(1+i*.34),.22,0);
  box(1.06,1.95,1.06,.52,silver,0,.48,0);
  for(let i=0;i<5;i++)box(.71,.07,.045,.02,ink,0,.83-i*.18,.515);
  pipe([[-.77,.4,0],[-.73,-.31,0],[0,-.82,0],[.73,-.31,0],[.77,.4,0]],.092,red);
  box(.17,.55,.18,.08,silver,0,-1.05,0);box(1.2,.21,.64,.1,red,0,-1.36,0);
 },
 person(){
  const disc=add(new T.CylinderGeometry(1.38,1.38,.26,64),wine,0,0,-.18);disc.rotation.x=Math.PI/2;
  const rim=add(new T.TorusGeometry(1.38,.055,16,80),silver,0,0,-.04);
  const torso=add(new T.SphereGeometry(1,40,28),red,0,-.72,.12);torso.scale.set(1.06,.78,.5);
  ball(0,.38,.2,.62,.64,.56,pink);
  ball(.36,-.45,.6,.11,.11,.07,silver);
  rim.rotation.z=.2;
 },
 box(){
  box(1.92,1.78,1.3,.14,wine,0,-.1,0);
  box(1.8,1.66,.26,.07,red,0,-.1,.62);
  box(.38,1.8,.07,.025,paper,0,-.1,.79);
  box(1.8,.38,.07,.025,paper,0,-.1,.795);
  box(.38,.2,1.4,.02,paper,0,.86,0);
  box(.64,.64,.06,.03,paper,-.42,-.34,.82);
  for(let i=0;i<3;i++)box(.4,.07,.03,.015,ink,-.42,-.15-i*.16,.86);
  ball(.58,.48,.8,.19,.19,.12,pink);
 },
 clock(){
  const rim=add(new T.CylinderGeometry(1.38,1.38,.34,64),red,0,0,-.1);rim.rotation.x=Math.PI/2;
  const faceDisc=add(new T.CylinderGeometry(1.1,1.1,.14,64),paper,0,0,.15);faceDisc.rotation.x=Math.PI/2;
  const bezel=add(new T.TorusGeometry(1.13,.07,16,80),silver,0,0,.23);
  for(let i=0;i<12;i++){
   const a=i*Math.PI/6, big=i%3===0;
   const tick=box(big?.085:.05,big?.22:.14,.05,.02,ink,Math.sin(a)*(big?.72:.78),Math.cos(a)*(big?.72:.78),.24);
   tick.rotation.z=-a;
  }
  const hand=(len,w,a)=>{const g=new T.BoxGeometry(w,len,.07);g.translate(0,len/2,0);const m=add(g,ink,0,0,.3);m.rotation.z=a;};
  hand(.98,.11,-1.05);hand(.66,.13,1.0);
  ball(0,0,.34,.14,.14,.1,silver);
  box(.34,.22,.28,.08,silver,0,1.5,-.06);
  box(.5,.16,.5,.07,wine,0,1.63,-.06);
 },
 check(){
  const back=add(new T.CylinderGeometry(1.4,1.4,.28,64),silver,0,0,-.1);back.rotation.x=Math.PI/2;
  const front=add(new T.CylinderGeometry(1.16,1.16,.24,64),red,0,0,.12);front.rotation.x=Math.PI/2;
  pipe([[-.58,.02,.33],[-.15,-.43,.33],[.64,.48,.33]],.115,white);
 },
 chat(){
  const back=box(1.7,1.15,.32,.14,silver,.36,-.46,-.16);back.rotation.z=-.07;
  box(2.15,1.42,.42,.16,red,-.12,.3,.1);
  const tail=box(.56,.5,.34,.13,red,-.74,-.5,.1);tail.rotation.z=.72;
  for(const x of [-.7,-.12,.46])ball(x,.3,.36,.14,.14,.08,paper);
 },
 warning(){
  const pts=[[0,1.38],[1.36,-.94],[-1.36,-.94]];
  face(pts,.28,.12,wine,0);
  face(pts.map(([x,y])=>[x*.84,y*.84+.03]),.12,.08,red,.32);
  box(.2,.62,.08,.04,white,0,.12,.48);
  ball(0,-.5,.47,.14,.14,.09,white);
 },
 money(){
  box(1.5,.5,.08,.03,grey,.08,.98,-.22).rotation.z=-.1;
  box(1.5,.5,.08,.03,paper,.1,1.05,-.08).rotation.z=.05;
  box(2.18,1.52,.56,.18,red,0,-.08,0);
  box(2.18,1.08,.12,.06,wine,0,-.3,.32);
  box(.98,.16,.06,.03,paper,.28,-.08,.4);
  const coin=add(new T.CylinderGeometry(.38,.38,.16,48),silver,.86,-.18,.36);coin.rotation.x=Math.PI/2;
  ball(.86,-.18,.46,.15,.15,.07,red);
 },
 layers(){
  for(let i=2;i>=0;i--){
   const slab=box(1.92-i*.1,.34,.92,.1,[wine,red,pink][i],0,-.56+i*.52,-.14*i);
   slab.rotation.x=.4;
  }
  ball(0,1.06,.16,.2,.2,.16,silver);
 },
 calendar(){
  box(2.1,2.18,.34,.13,red,0,-.02,-.14);
  box(1.86,1.76,.12,.05,paper,0,-.17,.14);
  box(1.88,.42,.16,.06,wine,0,.77,.18);
  for(const x of [-.66,.66]){
   const peg=add(new T.CylinderGeometry(.09,.09,.62,24),silver,x,1.12,.0);peg.rotation.x=Math.PI/2;
  }
  for(let r=0;r<3;r++)for(let c=0;c<3;c++){
   const hot=r===1&&c===1;
   box(.34,.26,.07,.03,hot?red:grey,-.55+c*.55,.28-r*.44,.23);
   if(hot){
    box(.2,.055,.03,.015,white,-.55,.3,.29).rotation.z=.62;
    box(.17,.055,.03,.015,white,-.58,.26,.29).rotation.z=-.62;
   }
  }
 }
};
window.bake=name=>{
 if(group)scene.remove(group);
 group=new T.Group();scene.add(group);make[name]();
 const sheet=document.createElement("canvas");sheet.width=320*5;sheet.height=320*4;
 const ctx=sheet.getContext("2d");ctx.imageSmoothingQuality="high";
 for(let i=0;i<20;i++){
  const u=i/19, lag=(1-u)**3;
  group.rotation.set(.18+lag*.38,-.35+lag*1.15,(name==="phone"?.66:name==="brain"?-.15:-.1)-lag*.25);
  renderer.render(scene,camera);ctx.drawImage(renderer.domElement,i%5*320,Math.floor(i/5)*320,320,320);
 }
 return sheet.toDataURL("image/webp",.95);
};
