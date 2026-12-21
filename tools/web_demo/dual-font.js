"use strict";
// Select actual character ROM data before PCjs constructs its adapters.
// This is equivalent to changing character generator ROMs and rebooting.
let nicFontChoice="clean";
try{if(localStorage.getItem("nic-dual-font")==="period")nicFontChoice="period"}catch(e){}
document.getElementById("dual-font").value=nicFontChoice;
const fontROM="/dual-assets/font-"+nicFontChoice+"-1219.json";
for(const element of document.querySelectorAll(".pcx86-video-object")){
  const config=JSON.parse(element.getAttribute("data-value"));
  config.fontROM=fontROM;
  element.setAttribute("data-value",JSON.stringify(config));
}
