const {chromium}=require('playwright');
(async()=>{const b=await chromium.launch();const p=await b.newPage();await p.goto('file://'+process.argv[2]);
await p.pdf({path:process.argv[3],format:'Letter',printBackground:true,displayHeaderFooter:true,headerTemplate:'<span></span>',footerTemplate:'<div style="font-size:7px;color:#888;width:100%;text-align:center">Roofing Force sales manager report · page <span class="pageNumber"></span> of <span class="totalPages"></span></div>',margin:{top:'0.4in',bottom:'0.5in',left:'0.4in',right:'0.4in'}});await b.close();console.log('ok')})();
