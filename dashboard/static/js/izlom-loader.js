/*
 * Izlom: real-time glass sculpture, modelled from the approved raster concept.
 * The fracture is a separate, closed three-dimensional mesh. No simulated
 * percentages or claims about a particular search are displayed.
 * Vendor: Three.js r180 (MIT); source and build instructions in docs.
 */
import {
  WebGLRenderer, Scene, OrthographicCamera, Vector3, Group, BufferGeometry,
  Float32BufferAttribute, Mesh, MeshPhysicalMaterial, MeshBasicMaterial,
  PlaneGeometry, BoxGeometry, Color, PMREMGenerator, DoubleSide,
  AmbientLight, DirectionalLight, ACESFilmicToneMapping, SRGBColorSpace
} from 'three';

const stage=document.getElementById('search-wait-art');
if(stage){
  const canvas=stage.querySelector('canvas'), fallback=stage.querySelector('.glass-fallback');
  const bodyLabel=stage.querySelector('.glass-body-label'), shardLabel=stage.querySelector('.glass-shard-label');
  const bodyLine=stage.querySelector('.glass-body-line'), shardLine=stage.querySelector('.glass-shard-line');
  let renderer, camera, scene, model, fragment, fragmentAnchor, ready=false, running=false, raf=0, start=0, paused=false;
  const reduced=window.matchMedia('(prefers-reduced-motion: reduce)');
  const PI=Math.PI, TAU=2*PI, split=.56;
  const lerp=(a,b,t)=>a+(b-a)*t;
  const clamp=x=>Math.max(0,Math.min(1,x));
  const ease=x=>{x=clamp(x);return x*x*(3-2*x)};
  const center=t=>new Vector3(-.26+.45*t,-.43+1.37*t*t,1.15-2.04*t);
  // A rounded triangular annulus with a curved axis and twisting cross section:
  // two open faces, substantial thickness, and actual inner wall.
  function point(theta,t,r){
    const ang=theta+.38*t+.15;
    const wave=1+.16*Math.cos(3*ang+.55)+.018*Math.cos(6*ang-1.1);
    const outer=1.30*(1-.09*t), inner=.79*(1-.11*t);
    const radius=lerp(inner,outer,r)*wave;
    const tilt=.06+1.06*t;
    const p=center(t);
    p.x+=radius*Math.cos(ang);
    p.y+=radius*Math.sin(ang)*Math.cos(tilt);
    p.z+=radius*Math.sin(ang)*Math.sin(tilt);
    return p;
  }
  // The cut curves follow a gently jagged crack through the rear rim.
  const lo=t=>.08+.22*(t-split)+.045*Math.sin((t-split)*19);
  const hi=t=>1.20-.16*(t-split)-.045*Math.sin((t-split)*13);
  function surface(vertices,indices,nu,nv,fn,flip=false){
    const base=vertices.length/3;
    for(let j=0;j<=nv;j++)for(let i=0;i<=nu;i++){
      const p=fn(i/nu,j/nv);vertices.push(p.x,p.y,p.z);
    }
    for(let j=0;j<nv;j++)for(let i=0;i<nu;i++){
      const a=base+j*(nu+1)+i,b=a+1,c=a+nu+1,d=c+1;
      if(flip)indices.push(a,c,b,b,c,d);else indices.push(a,b,c,b,d,c);
    }
  }
  function geometry(shard){
    const v=[],idx=[];
    const arc=(start,end,t,u)=>lerp(start(t),end(t),u);
    // Outer and inner wall of a segment of the loft.
    function walls(t0,t1,a,b){
      for(const r of [0,1])surface(v,idx,96,24,(u,w)=>{
        const t=lerp(t0,t1,w);return point(arc(a,b,t,u),t,r);
      },r===1);
    }
    // Rounded lip, with a slight relief at the front/back of the ring.
    function cap(t,a,b,reverse,round=true){
      surface(v,idx,96,10,(u,w)=>{
        const z=round ? t+(reverse?1:-1)*.075*Math.sin(PI*w):t;
        return point(arc(a,b,t,u),z,1-w);
      },reverse);
    }
    function edge(a,reverse){
      surface(v,idx,10,26,(u,w)=>{
        const t=lerp(split,1,w);return point(a(t),t,u);
      },reverse);
    }
    if(shard){
      walls(split,1,lo,hi);cap(split,lo,hi,false,false);cap(1,lo,hi,true);edge(lo,false);edge(hi,true);
    }else{
      walls(0,split,()=>0,()=>TAU);walls(split,1,hi,t=>lo(t)+TAU);
      cap(0,()=>0,()=>TAU,false);
      cap(split,lo,hi,true,false);cap(1,hi,t=>lo(t)+TAU,true);
      edge(lo,true);edge(hi,false);
    }
    const g=new BufferGeometry();
    g.setAttribute('position',new Float32BufferAttribute(v,3));
    g.setIndex(idx);g.computeVertexNormals();g.computeBoundingBox();return g;
  }
  function studioEnvironment(r){
    const room=new Scene(); room.background=new Color('#17121c');
    const box=new Mesh(new BoxGeometry(18,18,18),new MeshBasicMaterial({color:'#17121c',side:DoubleSide}));room.add(box);
    // Large luminous photographic strip boxes. Their shapes are reflected and
    // refracted by the glass, instead of painted as fake coloured outlines.
    const panels=[
      [[-4.8,3.8,2.4],[2.5,5.8],'#fff4e3',7],
      [[4.7,1.9,1.4],[1.35,5.7],'#ebf2ff',8],
      [[.5,5.9,-1.2],[5.3,1.9],'#fff9ef',9],
      [[1.8,-2.9,4.0],[3.6,.7],'#e8c1e9',4],
      [[-1.5,2.5,-5.7],[.95,5.3],'#b0c5ff',6],
      [[3.5,-2.2,-4],[2.8,1.4],'#c6f3f5',4],
      [[-4.2,-2.1,-1.8],[1.2,3.1],'#4b365f',1.8]
    ];
    for(const [pos,size,color,intensity] of panels){
      const c=new Color(color).multiplyScalar(intensity);
      const m=new Mesh(new PlaneGeometry(...size),new MeshBasicMaterial({color:c,side:DoubleSide}));
      m.position.set(...pos);m.lookAt(0,0,0);room.add(m);
    }
    const pmrem=new PMREMGenerator(r);const env=pmrem.fromScene(room,.025);
    room.traverse(o=>{if(o.isMesh){o.geometry.dispose();o.material.dispose();}});pmrem.dispose();
    return env;
  }
  function initialize(){
    if(ready)return true;
    try{
      renderer=new WebGLRenderer({canvas,antialias:true,alpha:false,powerPreference:'high-performance'});
      renderer.setPixelRatio(Math.min(window.devicePixelRatio||1,2.25));
      renderer.outputColorSpace=SRGBColorSpace;
      renderer.toneMapping=ACESFilmicToneMapping;renderer.toneMappingExposure=1.03;
      scene=new Scene();scene.background=new Color('#f7f1e5');
      const env=studioEnvironment(renderer);scene.environment=env.texture;
      const material=new MeshPhysicalMaterial({
        color:0xf5f2ff,metalness:.11,roughness:.035,transmission:.92,
        thickness:.55,ior:1.62,dispersion:1.0,attenuationColor:new Color('#eee5ff'),
        attenuationDistance:4,clearcoat:1,clearcoatRoughness:.018,
        iridescence:1,iridescenceIOR:1.55,iridescenceThicknessRange:[110,800],
        envMapIntensity:1.7,side:DoubleSide
      });
      material.onBeforeCompile=shader=>{
        shader.fragmentShader=shader.fragmentShader.replace('#include <opaque_fragment>',`
          // A thin dispersive coating accentuates iridescent studio reflections.
          float f = pow(1.0 - clamp(abs(dot(normal, normalize(vViewPosition))), 0.0, 1.0), 1.2);
          float angle = normal.x * 0.49 + normal.y * 0.39 + normal.z * 0.36 + f * 0.6;
          vec3 rainbow = 0.5 + 0.5 * cos(6.2831853 * (angle + vec3(0.0, 0.34, 0.67)));
          rainbow = pow(rainbow, vec3(1.6));
          float stripe = smoothstep(0.1, 0.95, 0.5 + 0.5 * sin(16.0 * angle));
          float strength = 0.035 + f * (0.25 + stripe * 0.45);
          outgoingLight = mix(outgoingLight * (1.0 - f * 0.4), rainbow * (0.9 + stripe * 0.7) + vec3(0.035,0.015,0.075), strength);
          #include <opaque_fragment>`);
      };
      model=new Group();model.add(new Mesh(geometry(false),material));
      const piece=geometry(true);fragmentAnchor=piece.boundingBox.getCenter(new Vector3());
      // A local pivot at the piece's centroid; it can genuinely rotate & separate.
      piece.translate(-fragmentAnchor.x,-fragmentAnchor.y,-fragmentAnchor.z);
      fragment=new Mesh(piece,material);fragment.position.copy(fragmentAnchor);model.add(fragment);
      scene.add(model);scene.add(new AmbientLight(0xfff7f1,.1));
      const key=new DirectionalLight(0xffffff,1.5);key.position.set(3,5,4);scene.add(key);
      camera=new OrthographicCamera(-3.55,3.55,2.7,-2.7,.1,100);
      camera.position.set(3.0,2.1,7.0);camera.lookAt(0,.05,0);
      canvas.addEventListener('webglcontextlost',event=>{event.preventDefault();stop();stage.dataset.renderer='fallback';});
      ready=true;stage.dataset.renderer='webgl';
      return true;
    }catch(error){stage.dataset.renderer='fallback';return false;}
  }
  function resize(){
    const w=stage.clientWidth||480,h=stage.clientHeight||330;
    if(!renderer||!camera)return;
    const a=w/h;camera.left=-2.65*a;camera.right=2.65*a;camera.top=2.65;camera.bottom=-2.65;
    camera.updateProjectionMatrix();renderer.setSize(w,h,false);
  }
  function projected(p){const v=p.project(camera);return {x:(v.x+1)*300,y:(1-v.y)*200};}
  function callout(label,line,p,left,opacity){
    label.style.opacity=String(opacity);label.style.transform=`translateY(${(left?-1:1)*(1-opacity)*12}px)`;line.style.opacity=String(opacity);
    const x=left?30:570, y=left?57:340;
    const elbow=left?135:465;
    line.setAttribute('d',`M ${x} ${y} H ${elbow} L ${p.x.toFixed(1)} ${p.y.toFixed(1)}`);
  }
  function draw(seconds){
    if(!ready)return;
    const t=((seconds%8)+8)%8/8;
    const flight=t<.18?0:t<.40?ease((t-.18)/.22):t<.62?1:t<.88?1-ease((t-.62)/.26):0;
    // Rotation about the upright axis is true geometry rotation, not screen spin.
    model.rotation.set(-.05+.055*Math.sin(t*TAU),.15+t*TAU,.03);
    const lift=flight*(.72+.12*Math.sin(t*TAU*3));
    fragment.position.copy(fragmentAnchor).add(new Vector3(1.0*flight,lift,-.10*flight));
    fragment.rotation.set(.24*flight,.67*flight,.37*flight);
    model.updateMatrixWorld(true);
    renderer.render(scene,camera);
    const bodyPoint=projected(model.localToWorld(t>.20&&t<.84?point(lo(split),split,1):point(2.15,.12,1)));
    const shardPoint=projected(fragment.getWorldPosition(new Vector3()));
    const mainOpacity=ease(t/.08)*(1-ease((t-.87)/.09));
    const brokenOpacity=ease((t-.23)/.12)*(1-ease((t-.73)/.12));
    bodyLabel.textContent=t>.88?'Целая форма':t>.20&&t<.84?'Точка излома':'Текущий навык';
    shardLabel.textContent='Сигнал снижения';
    callout(bodyLabel,bodyLine,bodyPoint,true,mainOpacity);
    callout(shardLabel,shardLine,shardPoint,false,brokenOpacity);
    stage.dataset.phase=flight<.001?'assembled':flight>.999?'floating':'fracturing';
    stage.dataset.flight=flight.toFixed(4);
  }
  function frame(now){if(!running||paused||stage.hidden)return;draw((now-start)/1000);raf=requestAnimationFrame(frame);}
  function stop(){running=false;cancelAnimationFrame(raf);}
  function sync(){
    if(stage.hidden){stop();return;}
    if(!initialize())return;
    if(running)return;
    resize();start=performance.now();paused=false;
    if(reduced.matches){draw(0);return;}
    running=true;draw(0);raf=requestAnimationFrame(frame);
  }
  new MutationObserver(sync).observe(stage,{attributes:true,attributeFilter:['hidden']});
  new ResizeObserver(()=>{if(!stage.hidden&&ready){resize();if(reduced.matches)draw(0);}}).observe(stage);
  reduced.addEventListener('change',()=>{stop();sync();});
  // Deterministic capture hook used by the browser regression test, not a progress indicator.
  stage.previewFrame=seconds=>{if(stage.hidden||!initialize())return false;paused=true;cancelAnimationFrame(raf);resize();draw(seconds);return true;};
  stage.resumePreview=()=>{if(stage.hidden||!ready||reduced.matches)return;paused=false;running=true;start=performance.now();raf=requestAnimationFrame(frame);};
  fallback.hidden=false;sync();
}
