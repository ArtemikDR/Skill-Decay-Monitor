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
  const bodyLabel=stage.querySelector('.glass-body-label'), shardLabel=stage.querySelector('.glass-shard-label'), auxLabel=stage.querySelector('.glass-aux-label');
  const bodyLine=stage.querySelector('.glass-body-line'), shardLine=stage.querySelector('.glass-shard-line'), auxLine=stage.querySelector('.glass-aux-line');
  let renderer, camera, scene, model, fragment, fragmentAnchor, ready=false, running=false, raf=0, start=0, paused=false;
  const reduced=window.matchMedia('(prefers-reduced-motion: reduce)');
  const PI=Math.PI, TAU=2*PI;
  const lerp=(a,b,t)=>a+(b-a)*t;
  const clamp=x=>Math.max(0,Math.min(1,x));
  const ease=x=>{x=clamp(x);return x*x*(3-2*x)};
  const mix2=(a,b,t)=>[lerp(a[0],b[0],t),lerp(a[1],b[1],t)];
  const corners=[[0,-1.30],[1.24,.66],[-1.24,.66]];
  // Trace the rounded triangle in the approved design. Straight face sections
  // connect true quadratic corner fillets, not a sinusoidal/clover outline.
  const rounding=.39;
  const before=corners.map((p,i)=>mix2(corners[(i+2)%3],p,1-rounding));
  const after=corners.map((p,i)=>mix2(p,corners[(i+1)%3],rounding));
  function contour(theta){
    const raw=((theta%TAU)+TAU)%TAU/TAU*3, i=Math.floor(raw), u=raw-i;
    if(u<.48){
      const t=u/.48, a=mix2(before[i],corners[i],t), b=mix2(corners[i],after[i],t);
      return mix2(a,b,t);
    }
    return mix2(after[i],before[(i+1)%3],(u-.48)/.52);
  }
  // Two recognisable triangular openings on a hefty, almost prismatic loft.
  // The rear ring is gently tilted and twisted; large sides remain nearly planar.
  const center=t=>new Vector3(.20*t,-.35+1.05*t*t,1.18-2.36*t);
  function point(theta,t,r){
    const p2=contour(theta), twist=-.22+.43*t;
    const c=Math.cos(twist),sn=Math.sin(twist);
    const bevel=Math.max(0,1-Math.min(Math.abs(t),Math.abs(1-t))/.065);
    const lip=.035*(1-Math.cos(PI*bevel))/2;
    const outer=1.48-.24*t-lip, inner=.97-.14*t+lip;
    const scale=lerp(inner,outer,r);
    const x=(p2[0]*c-p2[1]*sn)*scale,y=(p2[0]*sn+p2[1]*c)*scale;
    const tilt=.03+1.60*t*t;
    const p=center(t);
    p.x+=x;p.y+=y*Math.cos(tilt);p.z+=y*Math.sin(tilt);
    return p;
  }
  // Diagonal wedge spans the right side of the rear lip; its edges are a
  // slightly jagged true fracture, not a floating icon.
  const lo=1.04,hi=2.44,mid=(lo+hi)/2;
  // The fragment tapers diagonally into the broad side wall, like the triangular
  // chip in the reference, rather than being a rectangular slab.
  const splitAt=theta=>{const d=Math.atan2(Math.sin(theta-mid),Math.cos(theta-mid));const taper=Math.exp(-Math.pow(d/.48,2));return .94-.43*taper+.022*taper*Math.sin(theta*15);};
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
    const arc=(a,b,u)=>lerp(a,b,u);
    function walls(a,b,from,to){
      for(const r of [0,1])surface(v,idx,120,40,(u,w)=>{
        const theta=arc(a,b,u),t=lerp(from(theta),to(theta),w);
        return point(theta,t,r);
      },r===1);
    }
    function cap(a,b,depth,reverse,lip=false){
      surface(v,idx,120,16,(u,w)=>{const theta=arc(a,b,u),t=depth(theta)+(lip?(reverse?1:-1)*.063*Math.sin(PI*w):0);return point(theta,t,1-w);},reverse);
    }
    function edge(theta,reverse){
      surface(v,idx,12,30,(u,w)=>point(theta,lerp(splitAt(theta),1,w),u),reverse);
    }
    if(shard){
      walls(lo,hi,splitAt,()=>1);cap(lo,hi,splitAt,false);cap(lo,hi,()=>1,true,true);edge(lo,false);edge(hi,true);
    }else{
      // One full front ring, partial rear ring and both closed fracture faces.
      walls(0,TAU,()=>0,splitAt);walls(hi,lo+TAU,splitAt,()=>1);
      cap(0,TAU,()=>0,false,true);cap(lo,hi,splitAt,true);cap(hi,lo+TAU,()=>1,true,true);edge(lo,true);edge(hi,false);
    }
    const g=new BufferGeometry();
    g.setAttribute('position',new Float32BufferAttribute(v,3));
    g.setIndex(idx);g.computeVertexNormals();g.computeBoundingBox();return g;
  }
  function studioEnvironment(r){
    const room=new Scene(); room.background=new Color('#100c16');
    const box=new Mesh(new BoxGeometry(18,18,18),new MeshBasicMaterial({color:'#100c16',side:DoubleSide}));room.add(box);
    // Large luminous photographic strip boxes. Their shapes are reflected and
    // refracted by the glass, instead of painted as fake coloured outlines.
    const panels=[
      [[-4.8,3.8,2.4],[1.20,5.8],'#fff4e3',9],
      [[4.7,1.9,1.4],[.65,5.7],'#ebf2ff',10],
      [[.5,5.9,-1.2],[5.3,.85],'#fff9ef',10],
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
        color:0xfafaff,metalness:.27,roughness:.018,transmission:.70,
        thickness:.58,ior:1.52,dispersion:.95,attenuationColor:new Color('#eee5ff'),
        attenuationDistance:4,clearcoat:1,clearcoatRoughness:.018,
        iridescence:.72,iridescenceIOR:1.55,iridescenceThicknessRange:[180,650],
        envMapIntensity:1.35,side:DoubleSide
      });
      material.onBeforeCompile=shader=>{
        shader.fragmentShader=shader.fragmentShader.replace('#include <opaque_fragment>',`
          // A thin dispersive coating accentuates iridescent studio reflections.
          float f = pow(1.0 - clamp(abs(dot(normal, normalize(vViewPosition))), 0.0, 1.0), 1.2);
          float angle = normal.x * 0.49 + normal.y * 0.39 + normal.z * 0.36 + f * 0.6;
          vec3 rainbow = 0.5 + 0.5 * cos(6.2831853 * (angle + vec3(0.0, 0.34, 0.67)));
          rainbow = pow(rainbow, vec3(1.6));
          float stripe = smoothstep(0.1, 0.95, 0.5 + 0.5 * sin(16.0 * angle));
          float bright = max(outgoingLight.r, max(outgoingLight.g,outgoingLight.b));
          float glint = smoothstep(0.62, 2.8, bright);
          float strength = 0.025 + f * (0.18 + stripe * 0.55) + glint * 0.12;
          vec3 shadedGlass = outgoingLight * (0.20 + 0.80 * glint) + vec3(0.015,0.009,0.035);
          outgoingLight = mix(shadedGlass, rainbow * (0.75 + stripe * 1.4) + vec3(0.025,0.01,0.055), strength);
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
      camera.position.set(4.4,5.3,7.5);camera.lookAt(0,.05,0);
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
    const spin=TAU*(.24*t+.76*ease((t-.34)/.66));
    model.rotation.set(-.025+.04*Math.sin(t*TAU),-.04+spin,-.035);
    const lift=flight*(.72+.12*Math.sin(t*TAU*3));
    fragment.position.copy(fragmentAnchor).add(new Vector3(1.15*flight,lift,-.10*flight));
    fragment.rotation.set(.24*flight,.67*flight,.37*flight);
    model.updateMatrixWorld(true);
    renderer.render(scene,camera);
    const bodyPoint=projected(model.localToWorld(t>.20&&t<.84?point(lo,splitAt(lo),1):point(3.25,.12,1)));
    const shardPoint=projected(fragment.getWorldPosition(new Vector3()));
    const mainOpacity=ease(t/.08)*(1-ease((t-.87)/.09));
    const brokenOpacity=ease((t-.23)/.12)*(1-ease((t-.73)/.12));

    callout(bodyLabel,bodyLine,bodyPoint,true,mainOpacity);
    callout(shardLabel,shardLine,shardPoint,false,brokenOpacity);
    const auxPoint=projected(model.localToWorld(point(4.7,.78,1)));
    const ao=ease((t-.05)/.12)*(1-ease((t-.5)/.14));
    auxLabel.style.opacity=String(ao);auxLabel.style.transform=`translateX(${(1-ao)*12}px)`;
    auxLine.style.opacity=String(ao);
    auxLine.setAttribute('d',`M 570 67 H 468 L ${auxPoint.x.toFixed(1)} ${auxPoint.y.toFixed(1)}`);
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
