// Uses the same drawing code as the browser. FFmpeg supplies cropped CFR frames.
const fs = require('node:fs')
const {createCanvas,ImageData}=require('@napi-rs/canvas')
globalThis.Path2D=require('@napi-rs/canvas').Path2D
const {draw}=require('./draw.js')
const {directShots}=require('./shots.js')
const {styles,localPlan,validPlan,bands}=require('./plan.js')
const {width:w,height:h,count,lines,style,plan,band,calm}=JSON.parse(fs.readFileSync('timeline.json','utf8'))
if(!Object.hasOwn(styles,style)||!bands.includes(band)||!lines.length)throw Error('Invalid timeline')
const beats=plan??localPlan(lines,style)
if(!validPlan(beats,lines.map(l=>l.text)))throw Error('Invalid director plan')
const canvas=createCanvas(w,h)
const camera=style.startsWith('th')?createCanvas(w,h):null
const image=camera?new ImageData(w,h):null
if(camera)Object.assign(camera,{videoWidth:w,videoHeight:h,readyState:4})
const takes=directShots(lines,style,count/30)
let index=0
for(let frame=0;frame<count;frame++){
 if(camera){
  for(let offset=0;offset<image.data.length;){
   const n=fs.readSync(0,image.data,offset,image.data.length-offset,null)
   if(!n)throw Error('Short video')
   offset+=n
  }
  camera.getContext('2d').putImageData(image,0,0)
 }
 const time=frame/30
 while(index+1<lines.length&&lines[index+1].start<=time)index++
 draw(canvas,camera,style,beats[index],lines[index].text,time-lines[index].start,index,band,calm,takes.find(s=>s.start<=time&&time<s.end),time)
 const data=canvas.data()
 for(let i=0;i<data.length;)i+=fs.writeSync(1,data,i,data.length-i)
}
