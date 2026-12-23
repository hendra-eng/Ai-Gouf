import { jsPDF } from 'jspdf';
import autoTableImport from 'jspdf-autotable';
const autoTable: typeof autoTableImport = typeof autoTableImport === 'function' ? autoTableImport : (autoTableImport as unknown as {default:typeof autoTableImport}).default;
import type {JournalEntryPdfData, JournalEntryPdfOptions} from './exportJournalEntryPdf';

const M=12;
const margin={left:M,right:M,top:15,bottom:17};
const dark:[number,number,number]=[17,24,39], gray:[number,number,number]=[107,114,128];
const border:[number,number,number]=[209,213,219];
const fmt=(n:number)=>'Rp '+n.toLocaleString('id-ID',{maximumFractionDigits:2});
const amount=(v:string)=>{const n=Number(v);return Number.isFinite(n)?n:0};
const lastY=(doc:jsPDF,fallback:number)=>(doc as jsPDF & {lastAutoTable?:{finalY:number}}).lastAutoTable?.finalY??fallback;
export function buildJournalEntryPdf(data:JournalEntryPdfData, options:JournalEntryPdfOptions, logo?:{dataUrl:string;width:number;height:number}|null, now=new Date()):jsPDF{
  const doc=new jsPDF({orientation:'portrait',unit:'mm',format:'a4'});
  const W=doc.internal.pageSize.getWidth(), H=doc.internal.pageSize.getHeight(), C=W-2*M;
  let x=M, logoH=0;
  if(logo&&logo.width>0&&logo.height>0){
    const scale=Math.min(32/logo.width,18/logo.height);
    logoH=logo.height*scale;
    doc.addImage(logo.dataUrl,'PNG',M,M,logo.width*scale,logoH); x+=logo.width*scale+4;
  }
  doc.setFont('helvetica','bold');doc.setFontSize(13);doc.setTextColor(...dark);
  const nameLines=doc.splitTextToSize(options.companyName||'',C/2-(x-M)-3) as string[];
  doc.text(nameLines,x,M+5);
  doc.setFontSize(15);doc.text('Journal Entry',W-M,M+5,{align:'right'});
  doc.setFont('helvetica','normal');doc.setFontSize(8);doc.setTextColor(...gray);
  const noLines=doc.splitTextToSize(data.jeNumber||'AUTO',C/2-3) as string[];
  doc.text(noLines,W-M,M+11,{align:'right'});
  const top=M+Math.max(logoH,nameLines.length*5+2,noLines.length*4+9)+4;
  doc.setDrawColor(...border);doc.line(M,top,W-M,top);
  // autoTable handles arbitrarily long header values, repeated/split rows, and margins.
  autoTable(doc,{startY:top+4,margin,theme:'grid',tableWidth:C,
    body:[[{content:'JE Number: '+(data.jeNumber||'AUTO')},{content:'Entry Date: '+data.entryDate},{content:'Period: '+data.period},{content:'Source Type: '+data.sourceType}],
          [{content:'Description: '+data.description,colSpan:2},{content:'Source Reference: '+data.sourceReference,colSpan:2}],
          ...(data.typeLabel?[[{content:'Type: '+data.typeLabel,colSpan:4}]]:[])],
    styles:{fontSize:9,cellPadding:2.5,overflow:'linebreak',textColor:dark,lineColor:border,lineWidth:.2,valign:'top'},
    columnStyles:{0:{cellWidth:C/4},1:{cellWidth:C/4},2:{cellWidth:C/4},3:{cellWidth:C/4}},
  });
  const debit=data.lines.reduce((s,l)=>s+amount(l.debit),0), credit=data.lines.reduce((s,l)=>s+amount(l.credit),0);
  const balanced=debit>0&&Math.abs(debit-credit)<.01&&data.lines.filter(l=>amount(l.debit)>0||amount(l.credit)>0).every(l=>!!l.account_code);
  // Explicit column widths add up to printable width; long descriptions wrap rather than shrink/clip.
  const desc=C-22-32-24-28-28;
  autoTable(doc,{startY:lastY(doc,top)+6,margin,tableWidth:C,theme:'grid',showHead:'everyPage',showFoot:'lastPage',rowPageBreak:'avoid',
    head:[['Account Code','Account Name','Description','Cost Center','Debit (IDR)','Credit (IDR)']],
    body:data.lines.map(l=>[l.account_code,l.account_name,l.description,l.cost_center,amount(l.debit)?fmt(amount(l.debit)):'',amount(l.credit)?fmt(amount(l.credit)):'']),
    foot:[[{content:balanced?'Balanced':'Needs review',colSpan:4,styles:{halign:'right'}},fmt(debit),fmt(credit)]],
    styles:{fontSize:8,cellPadding:2,overflow:'linebreak',valign:'top',lineColor:border,lineWidth:.2,textColor:dark,minCellHeight:8},
    headStyles:{fillColor:[243,244,246],textColor:dark,fontStyle:'bold'},
    footStyles:{fillColor:balanced?[240,253,244]:[254,242,242],textColor:dark,fontStyle:'bold'},
    columnStyles:{0:{cellWidth:22},1:{cellWidth:32},2:{cellWidth:desc},3:{cellWidth:24},4:{cellWidth:28,halign:'right'},5:{cellWidth:28,halign:'right'}},
    didParseCell:h=>{if(h.column.index>=4)h.cell.styles.halign='right';},
  });
  autoTable(doc,{startY:lastY(doc,top)+6,margin,tableWidth:C,theme:'grid',showHead:'everyPage',
    head:[['Notes (optional)']],body:[[data.notes||'']],styles:{fontSize:9,cellPadding:2.5,minCellHeight:12,overflow:'linebreak',textColor:dark,lineColor:border,lineWidth:.2},headStyles:{fillColor:[243,244,246],textColor:gray}});
  const stamp=new Intl.DateTimeFormat('en-GB',{day:'2-digit',month:'short',year:'numeric',hour:'2-digit',minute:'2-digit',hourCycle:'h23',timeZoneName:'short'}).format(now);
  const pages=doc.getNumberOfPages();
  for(let p=1;p<=pages;p++){
    doc.setPage(p);doc.setFont('helvetica','normal');doc.setFontSize(7.5);doc.setTextColor(...gray);doc.setDrawColor(...border);
    doc.line(M,H-12,W-M,H-12);
    const footer=doc.splitTextToSize('Printed by '+options.printedBy+' · '+stamp,C-32) as string[];
    doc.text(footer.slice(0,2),M,H-8);doc.text(`Page ${p} of ${pages}`,W-M,H-8,{align:'right'});
  }
  return doc;
}
