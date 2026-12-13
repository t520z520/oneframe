(caseName => {
  document.body.style = 'margin:0;overflow:hidden';
  document.body.innerHTML = '<canvas width="800" height="600"></canvas><div style="width:28px;height:28px;position:absolute;top:0;left:0"></div>';
  const canvas = document.querySelector("canvas");
  const marker = document.querySelector("div");
  let painter;
  window.framesPainted = 0;
  let renderer = null;
  if (caseName === "webgl") {
    const gl = canvas.getContext("webgl");
    if (!gl) throw Error("No WebGL");
    const dbg = gl.getExtension("WEBGL_debug_renderer_info");
    renderer = dbg ? gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER);
    const p = gl.createProgram();
    function shader(type, source) {
      const sh = gl.createShader(type);
      gl.shaderSource(sh,source);
      gl.compileShader(sh);
      if (!gl.getShaderParameter(sh,gl.COMPILE_STATUS)) throw Error(gl.getShaderInfoLog(sh));
      gl.attachShader(p,sh);
    }
    shader(gl.VERTEX_SHADER, 'attribute vec2 a; void main(){gl_Position=vec4(a,0.,1.);}');
    shader(gl.FRAGMENT_SHADER, `precision highp float; uniform float t;
      void main(){
        vec2 uv=gl_FragCoord.xy/600.;
        float v=0.;
        for(int i=1;i<=12;i++){
          float f=float(i);
          v+=sin(uv.x*f*8.+cos(uv.y*f*7.+t)+t)/f;
        }
        gl_FragColor=vec4(0.5+0.4*sin(v+vec3(0.,2.,4.)),1.);
      }`);
    gl.linkProgram(p);
    if (!gl.getProgramParameter(p,gl.LINK_STATUS)) throw Error(gl.getProgramInfoLog(p));
    gl.useProgram(p);
    const a=gl.getAttribLocation(p,"a"), u=gl.getUniformLocation(p,"t");
    gl.bindBuffer(gl.ARRAY_BUFFER,gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER,new Float32Array([-1,-1,3,-1,-1,3]),gl.STATIC_DRAW);
    gl.vertexAttribPointer(a,2,gl.FLOAT,false,0,0);
    gl.enableVertexAttribArray(a);
    painter = t => {gl.uniform1f(u,t);gl.drawArrays(gl.TRIANGLES,0,3)};
  } else {
    const ctx = canvas.getContext("2d");
    painter = t => {
      ctx.fillStyle = "#132837";
      ctx.fillRect(0,0,800,600);
      ctx.fillStyle = "white";
      ctx.font = "22px sans-serif";
      ctx.fillText("Session metrics",40,55);
      for(let j=0;j<6;j++){
        ctx.fillStyle = j%2?"#7edac7":"#82a9ef";
        for(let i=0;i<120;i++){
          const h=32+17*Math.sin(i/9+t+j)+9*Math.cos(i/4-t);
          ctx.fillRect(40+i*6,150+80*j-h,4,h);
        }
      }
    };
  }
  function frame(now){
    ++window.framesPainted;
    painter(now/500);
    marker.style.backgroundColor="rgb("+(window.framesPainted%256)+",101,202)";
    if(caseName!=="idle") requestAnimationFrame(frame);
  }
  frame(0);
  return [renderer, document.visibilityState,innerWidth,innerHeight];
})
