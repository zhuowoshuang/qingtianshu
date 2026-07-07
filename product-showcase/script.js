// 清数智算 Product Showcase Scripts v2
(function(){"use strict";
var sections=document.querySelectorAll(".section");
var navLinks=document.querySelectorAll(".nav-links a");
var dotsNav=document.getElementById("dotsNav");
var pm=window.matchMedia("(prefers-reduced-motion: reduce)");
var prefersReduced=pm.matches;

// Build dot navigation
sections.forEach(function(s,i){
  var a=document.createElement("a");
  a.href="#"+s.id;
  a.setAttribute("aria-label","跳转到第"+(i+1)+"屏");
  a.addEventListener("click",function(e){
    e.preventDefault();
    s.scrollIntoView({behavior:prefersReduced?"auto":"smooth"});
  });
  dotsNav.appendChild(a);
});
var dotLinks=dotsNav.querySelectorAll("a");

// Scroll tracking
var ticking=false,currentActive=0;
function updateActive(idx){
  if(idx===currentActive)return;
  currentActive=idx;
  navLinks.forEach(function(l){l.classList.remove("nav-active")});
  dotLinks.forEach(function(l){l.classList.remove("active")});
  if(navLinks[idx])navLinks[idx].classList.add("nav-active");
  if(dotLinks[idx])dotLinks[idx].classList.add("active");
}
function onScroll(){
  if(!ticking){
    requestAnimationFrame(function(){
      var closest=0,minDist=Infinity;
      sections.forEach(function(s,i){
        var d=Math.abs(s.getBoundingClientRect().top);
        if(d<minDist){minDist=d;closest=i;}
      });
      updateActive(closest);
      ticking=false;
    });
    ticking=true;
  }
}
window.addEventListener("scroll",onScroll,{passive:true});
onScroll();

// Intersection Observer for fade-in
var observer=new IntersectionObserver(function(entries){
  entries.forEach(function(e){
    if(e.isIntersecting)e.target.classList.add("visible");
  });
},{threshold:0.1});
document.querySelectorAll(".fade-in").forEach(function(el){observer.observe(el);});

// Radar chart — draw background grid + shape + labels
(function drawRadar(){
  var shape=document.getElementById("radarShape");
  if(!shape)return;

  var cx=140,cy=140,R=100;
  var labels=["估值","质量","成长","趋势","风险"];
  // Angles: top, top-left, bottom-left, bottom-right, top-right
  var anglesDeg=[270,342,54,126,198];
  var angles=anglesDeg.map(function(a){return a*Math.PI/180});

  // Background: concentric pentagons
  var bg=document.querySelector(".radar-bg");
  if(bg){
    for(var level=1;level<=3;level++){
      var r=R*level/3;
      var pts=angles.map(function(a){
        return (cx+r*Math.cos(a))+","+(cy-r*Math.sin(a));
      }).join(" ");
      bg.innerHTML+='<polygon points="'+pts+'" fill="none" stroke="var(--border)" stroke-width="1"/>';
    }
    // Axis lines
    angles.forEach(function(a){
      bg.innerHTML+='<line x1="'+cx+'" y1="'+cy+'" x2="'+(cx+R*Math.cos(a))+'" y2="'+(cy-R*Math.sin(a))+'" stroke="var(--border)" stroke-width="1"/>';
    });
  }

  // Radar shape: illustrate relative scores (示意)
  var scores=[20,30,20,20,10]; // 0-30 scale
  var maxScore=30;
  var shapePts=angles.map(function(a,i){
    var vt=1-scores[i]/maxScore;
    var r=R*vt;
    return (cx+r*Math.cos(a))+","+(cy-r*Math.sin(a));
  }).join(" ");
  shape.innerHTML='<polygon points="'+shapePts+'" fill="rgba(22,135,255,0.18)" stroke="#1687ff" stroke-width="2" stroke-linejoin="round"/>'+
    angles.map(function(a,i){
      var vt=1-scores[i]/maxScore;
      var r=R*vt;
      var x=cx+r*Math.cos(a),y=cy-r*Math.sin(a);
      return '<circle cx="'+x+'" cy="'+y+'" r="4" fill="#1687ff" stroke="#fff" stroke-width="1.5"/>';
    }).join("");

  // Labels
  var labelG=document.querySelector(".radar-labels");
  if(labelG){
    labelG.innerHTML=angles.map(function(a,i){
      var lx=cx+(R+30)*Math.cos(a),ly=cy-(R+30)*Math.sin(a);
      // Adjust text-anchor based on position
      var anchor="middle";
      if(a<Math.PI*0.3||a>Math.PI*1.7)anchor="start";
      else if(a>Math.PI*0.7&&a<Math.PI*1.3)anchor="end";
      return '<text x="'+lx+'" y="'+(ly+4)+'" text-anchor="'+anchor+'" font-size="13" fill="#17324d" font-weight="600" font-family="inherit">'+labels[i]+'</text>';
    }).join("");
  }
})();

// Toast
function showContact(){
  var toast=document.getElementById("contactToast");
  if(!toast)return;
  toast.classList.add("show");
  clearTimeout(toast._timeout);
  toast._timeout=setTimeout(function(){toast.classList.remove("show");},4500);
}
window.showContact=showContact;

// Keyboard navigation
document.addEventListener("keydown",function(e){
  if(e.key==="ArrowDown"||e.key==="ArrowRight"||e.key==="PageDown"){
    e.preventDefault();
    var next=Math.min(currentActive+1,sections.length-1);
    sections[next].scrollIntoView({behavior:prefersReduced?"auto":"smooth"});
  }
  if(e.key==="ArrowUp"||e.key==="ArrowLeft"||e.key==="PageUp"){
    e.preventDefault();
    var prev=Math.max(currentActive-1,0);
    sections[prev].scrollIntoView({behavior:prefersReduced?"auto":"smooth"});
  }
  if(e.key==="Home"){e.preventDefault();sections[0].scrollIntoView({behavior:prefersReduced?"auto":"smooth"});}
  if(e.key==="End"){e.preventDefault();sections[sections.length-1].scrollIntoView({behavior:prefersReduced?"auto":"smooth"});}
});

// Touch swipe
var touchY=0;
document.addEventListener("touchstart",function(e){touchY=e.touches[0].clientY;},{passive:true});
document.addEventListener("touchend",function(e){
  var dy=touchY-e.changedTouches[0].clientY;
  if(Math.abs(dy)<50)return;
  var cur=Math.round(window.scrollY/window.innerHeight);
  var tgt=dy>0?cur+1:cur-1;
  tgt=Math.max(0,Math.min(tgt,sections.length-1));
  sections[tgt].scrollIntoView({behavior:"smooth"});
},{passive:true});
})();
