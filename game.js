import * as THREE from 'https://cdn.jsdelivr.net/npm/three@0.160.0/build/three.module.js';

const scene = new THREE.Scene();
scene.background = new THREE.Color(0x9ab8c0);
scene.fog = new THREE.FogExp2(0x9ab8c0, 0.0085);

const camera = new THREE.PerspectiveCamera(67, innerWidth/innerHeight, .1, 700);
const renderer = new THREE.WebGLRenderer({antialias:true, powerPreference:'high-performance'});
renderer.setSize(innerWidth,innerHeight);
renderer.setPixelRatio(Math.min(devicePixelRatio,1.8));
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.12;
renderer.outputColorSpace = THREE.SRGBColorSpace;
document.body.appendChild(renderer.domElement);

scene.add(new THREE.HemisphereLight(0xc9e4f0,0x35402a,2.0));
const sun = new THREE.DirectionalLight(0xffe1b5,3.2);
sun.position.set(-80,120,70); sun.castShadow=true;
sun.shadow.mapSize.set(2048,2048);
sun.shadow.camera.left=-100;sun.shadow.camera.right=100;sun.shadow.camera.top=100;sun.shadow.camera.bottom=-100;
sun.shadow.bias=-0.00025;scene.add(sun);

const mat=(color,roughness=1,metalness=0)=>new THREE.MeshStandardMaterial({color,roughness,metalness});
const groundMat=mat(0x536c3d), roadMat=mat(0x77756b), woodMat=mat(0x6a442b), stoneMat=mat(0x777b79), roofMat=mat(0x613b2b);
const boxGeo=new THREE.BoxGeometry(1,1,1);
function box(parent,x,y,z,sx,sy,sz,m){const o=new THREE.Mesh(boxGeo,m);o.position.set(x,y,z);o.scale.set(sx,sy,sz);o.castShadow=true;o.receiveShadow=true;parent.add(o);return o}
function tree(x,z,scale=1){const g=new THREE.Group();g.position.set(x,0,z);scene.add(g);
 const trunk=new THREE.Mesh(new THREE.CylinderGeometry(.22*scale,.34*scale,2.4*scale,7),woodMat);trunk.position.y=1.2*scale;trunk.castShadow=true;g.add(trunk);
 for(let i=0;i<3;i++){const crown=new THREE.Mesh(new THREE.ConeGeometry((2.1-i*.35)*scale,3.1*scale,8),mat(i===1?0x365a32:0x426b3b));crown.position.y=(3.1+i*1.35)*scale;crown.castShadow=true;g.add(crown)}}
function house(x,z,scale=1){const g=new THREE.Group();g.position.set(x,0,z);scene.add(g);
 box(g,0,1.4*scale,0,5*scale,2.8*scale,4*scale,mat(0xc2a57a));
 const roof=new THREE.Mesh(new THREE.ConeGeometry(3.8*scale,2.5*scale,4),roofMat);roof.rotation.y=Math.PI/4;roof.position.y=3.9*scale;roof.scale.z=.8;roof.castShadow=true;g.add(roof);
 box(g,0,.8*scale,2.02*scale,.9*scale,1.6*scale,.12*scale,woodMat);
 for(let s of [-1,1])box(g,s*1.4*scale,1.8*scale,2.04*scale,.65*scale,.65*scale,.1*scale,mat(0x5d8290,.45));
}
function makeCityBlock(x,z){const h=5+Math.random()*12,w=4+Math.random()*5,d=4+Math.random()*5;
 const b=box(scene,x,h/2,z,w,h,d,mat([0x777d7b,0x9a958a,0x5e696d][Math.floor(Math.random()*3)]));
 for(let y=1.3;y<h-.5;y+=1.8)for(let xx=-w/2+.7;xx<w/2-.4;xx+=1.2){box(scene,x+xx,y,z+d/2+.06,.45,.65,.08,mat(0x355462,.35))}
}
const terrain=new THREE.Mesh(new THREE.PlaneGeometry(500,500,100,100),groundMat);terrain.rotation.x=-Math.PI/2;terrain.receiveShadow=true;scene.add(terrain);
// Slight rolling terrain vertex displacement
const pos=terrain.geometry.attributes.position;
for(let i=0;i<pos.count;i++){const x=pos.getX(i),z=pos.getY(i);pos.setZ(i,Math.sin(x*.035)*1.3+Math.cos(z*.045)*1.6+Math.sin((x+z)*.02)*.8)}
terrain.geometry.computeVertexNormals();

const road=box(scene,0,.025,0,12,.05,180,roadMat);road.receiveShadow=true;
for(let i=0;i<16;i++){tree(-15-Math.random()*20,-80+i*11,.8+Math.random()*.7);tree(16+Math.random()*24,-75+i*10,.8+Math.random()*.7)}
// Village
for(let i=0;i<9;i++)house(-25+(i%3)*10,-18+Math.floor(i/3)*12,.8+Math.random()*.25);
for(let i=0;i<18;i++)tree(-55+Math.random()*110,-55+Math.random()*105,.7+Math.random()*.8);
// City district beyond the village
for(let x=45;x<95;x+=12)for(let z=-55;z<30;z+=13)makeCityBlock(x,z);
box(scene,70,.05,-12,8,.1,95,roadMat);
// Lake and bridge
const water=new THREE.Mesh(new THREE.PlaneGeometry(40,55),new THREE.MeshStandardMaterial({color:0x315e70,roughness:.22,metalness:.15}));water.rotation.x=-Math.PI/2;water.position.set(-65,.02,20);scene.add(water);
for(let i=0;i<10;i++)box(scene,-65,.3+i*.03,-8+i*5,8,.4,4,woodMat);

// Player, stylized realistic proportions
const player=new THREE.Group();scene.add(player);
const skin=mat(0xc69b78), shirt=mat(0x394d4a), pants=mat(0x292f33), boots=mat(0x171b1c);
const body=new THREE.Group();player.add(body);
const torso=new THREE.Mesh(new THREE.CapsuleGeometry(.43,.85,6,10),shirt);torso.position.y=1.55;torso.castShadow=true;body.add(torso);
const head=new THREE.Mesh(new THREE.SphereGeometry(.28,16,12),skin);head.position.y=2.45;head.castShadow=true;body.add(head);
const hair=new THREE.Mesh(new THREE.SphereGeometry(.29,12,8,0,Math.PI*2,0,Math.PI*.55),mat(0x30251e));hair.position.y=2.55;body.add(hair);
const limbs=[];
function limb(x,y,len,m){const mesh=new THREE.Mesh(new THREE.CapsuleGeometry(.16,len-.25,4,8),m);mesh.position.set(x,y,0);mesh.castShadow=true;body.add(mesh);limbs.push(mesh);return mesh}
limb(-.23,.72,1,pants).rotation.z=.04;limb(.23,.72,1,pants).rotation.z=-.04;
limb(-.58,1.55,.9,shirt);limb(.58,1.55,.9,shirt);
for(const x of [-.23,.23]){const foot=box(body,x,.15,.15,.35,.25,.6,boots)}
player.position.set(0,0,45);

// Objectives and world progression
const worlds=[
 {name:'Зелёная долина',title:'Доберись до деревни',text:'Иди по дороге к светящемуся маяку у деревенской площади.',target:new THREE.Vector3(0,0,-12),color:0xffd66b},
 {name:'Старая деревня',title:'Пройди через мост',text:'Найди деревянный мост у озера и пересечь его.',target:new THREE.Vector3(-65,0,25),color:0x7ce8ff},
 {name:'Каменный город',title:'Достигни городских ворот',text:'Путь ведёт к высотным зданиям на востоке.',target:new THREE.Vector3(70,0,-35),color:0xff9a70}
];
let stage=0;
const beacon=new THREE.Mesh(new THREE.CylinderGeometry(.35,.6,3,12),new THREE.MeshStandardMaterial({color:0xffd36b,emissive:0xff9c28,emissiveIntensity:2}));
scene.add(beacon);
const ring=new THREE.Mesh(new THREE.TorusGeometry(2.2,.12,8,40),new THREE.MeshBasicMaterial({color:0xffd36b}));ring.rotation.x=Math.PI/2;scene.add(ring);
function setStage(){const w=worlds[stage];document.querySelector('#worldName').textContent=w.name;document.querySelector('#missionTitle').textContent=w.title;document.querySelector('#missionText').textContent=w.text;document.querySelector('#progress').textContent=`${stage} / 3`;beacon.position.copy(w.target);beacon.position.y=2;ring.position.copy(w.target);ring.position.y=.12;beacon.material.color.setHex(w.color);beacon.material.emissive.setHex(w.color);ring.material.color.setHex(w.color)}
setStage();

const keys={};addEventListener('keydown',e=>{keys[e.code]=true;if(['Space','ArrowUp','ArrowDown'].includes(e.code))e.preventDefault();if(e.code==='KeyE')interact()});
addEventListener('keyup',e=>keys[e.code]=false);
let yaw=0,pitch=.18,drag=false,lastX=0,lastY=0;
renderer.domElement.addEventListener('pointerdown',e=>{drag=true;lastX=e.clientX;lastY=e.clientY;renderer.domElement.setPointerCapture(e.pointerId)});
renderer.domElement.addEventListener('pointerup',()=>drag=false);
renderer.domElement.addEventListener('pointermove',e=>{if(!drag)return;yaw-=(e.clientX-lastX)*.004;pitch=Math.max(-.25,Math.min(.7,pitch+(e.clientY-lastY)*.003));lastX=e.clientX;lastY=e.clientY});
let jumpV=0,onGround=true,walkT=0,toastTimer=0;
const message=document.querySelector('#centerMessage');
function toast(s){message.textContent=s;message.style.opacity=1;toastTimer=2.5}
function interact(){const d=player.position.distanceTo(worlds[stage].target);if(d<7){stage++;if(stage>=worlds.length){stage=0;player.position.set(0,0,45);toast('Путешествие завершено! Новый круг начинается…')}else toast('Испытание пройдено! Новая локация открыта.');setStage()}else toast('Подойди ближе к ориентиру')}
const clock=new THREE.Clock();
function animate(){requestAnimationFrame(animate);const dt=Math.min(clock.getDelta(),.04);
 const forward=(keys.KeyW||keys.ArrowUp?1:0)-(keys.KeyS||keys.ArrowDown?1:0);
 const side=(keys.KeyD?1:0)-(keys.KeyA?1:0);
 const moving=forward!==0||side!==0;const speed=(keys.ShiftLeft||keys.ShiftRight?10:5.2);
 const dir=new THREE.Vector3(Math.sin(yaw),0,Math.cos(yaw));
 const right=new THREE.Vector3(Math.cos(yaw),0,-Math.sin(yaw));
 if(moving){const v=dir.multiplyScalar(forward).add(right.multiplyScalar(side)).normalize();player.position.addScaledVector(v,speed*dt);player.rotation.y=Math.atan2(v.x,v.z);walkT+=dt*(speed>7?12:8);body.position.y=Math.abs(Math.sin(walkT))*.06;limbs[0].rotation.x=Math.sin(walkT)*.45;limbs[1].rotation.x=-Math.sin(walkT)*.45;limbs[2].rotation.x=-Math.sin(walkT)*.5;limbs[3].rotation.x=Math.sin(walkT)*.5}else body.position.y=0;
 if(keys.Space&&onGround){jumpV=7;onGround=false}player.position.y+=jumpV*dt;jumpV-=19*dt;if(player.position.y<0){player.position.y=0;jumpV=0;onGround=true}
 player.position.x=THREE.MathUtils.clamp(player.position.x,-115,115);player.position.z=THREE.MathUtils.clamp(player.position.z,-115,115);
 const target=new THREE.Vector3(player.position.x,2.0,player.position.z);
 const camOffset=new THREE.Vector3(-Math.sin(yaw)*7,3.2+pitch*3, -Math.cos(yaw)*7);
 camera.position.lerp(target.clone().add(camOffset),1-Math.pow(.001,dt));camera.lookAt(target);
 beacon.rotation.y+=dt*.8;ring.rotation.z+=dt*.7;
 if(toastTimer>0){toastTimer-=dt;if(toastTimer<=0)message.style.opacity=0}
 renderer.render(scene,camera);
}
animate();
addEventListener('resize',()=>{camera.aspect=innerWidth/innerHeight;camera.updateProjectionMatrix();renderer.setSize(innerWidth,innerHeight)});
setTimeout(()=>{const l=document.querySelector('#loading');l.style.opacity=0;setTimeout(()=>l.remove(),1000)},700);
