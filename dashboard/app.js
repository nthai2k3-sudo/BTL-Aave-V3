"use strict";

const byId = id => document.getElementById(id);
const levels = {deep: "0,5×", medium: "1×", one_point_five: "1,5×", thin: "2×"};
const colors = {off:"#b7c5dd", on:"#70ddf3", binance:"#a1e5ba", source:"#f2ce77", target:"#f8a585"};
const options = {pre:"Trước sự kiện", post:"Sau sự kiện"};
const statuses = {eligible:"Có cụm đích hợp lệ", no_target:"Không có cụm đích trong phạm vi",
                  target_touched_before_B:"Đích đã chạm trước B"};
const state = {tab:"abm", index:null, summary:null, abm:null, history:null,
               reveal:false, frame:0, playback:null, abmRequest:0, historyRequest:0};
const format = new Intl.NumberFormat("vi-VN", {maximumFractionDigits:2});
const money = amount => amount == null ? "—" : format.format(amount);
const percent = amount => amount == null ? "—" : money(amount) + "%";
const bandName = band => band + "–" + (band + 1) + "%";
const eventTitle = {touch:"Chạm đích", break_at:"Thủng đích", recovery:"Hồi qua nguồn"};
const compact = new Intl.NumberFormat("vi-VN", {notation:"compact", maximumFractionDigits:1});
const safe = value => String(value).replace(/[&<>"']/g, letter => ({
    "&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"
})[letter]);
const hour = minute => String(Math.floor(minute / 60)).padStart(2,"0") + ":" + String(minute % 60).padStart(2,"0");

function optionsFor(select, pairs, active) {
    select.replaceChildren(...pairs.map(([value,label]) => new Option(label, value)));
    if (pairs.some(([value]) => String(value) === String(active))) select.value = active;
}

async function getData(path) {
    const response = await fetch(path,{cache:"no-store"});
    if (!response.ok) throw new Error("Không đọc được " + path);
    return response.json();
}


async function loadHistoryDay(day) {
    const data=await getData("data/history/"+day+".json");
    return {...data, cells:Array.isArray(data.cells) ? data.cells : []};
}

async function loadABMDay(day) {
    const data=await getData("data/abm/"+day+".json");
    if (Array.isArray(data.cells) && data.cells.length) return data;
    // A dashboard served during a data refresh can receive an older ABM payload.
    const snapshot=await loadHistoryDay(day).catch(()=>null);
    return {...data, cells:snapshot?.date === day ? snapshot.cells : []};
}

function loadError(error) {
    byId("load-error").hidden = !error;
    byId("load-error").textContent = error ? error.message : "";
}

function table(headings, rows) {
    return '<div class="table-scroll"><table><thead><tr>' +
        headings.map(label => '<th scope="col">' + safe(label) + "</th>").join("") +
        "</tr></thead><tbody>" + rows.map(row => "<tr>" + row.map((value,index) =>
            index ? "<td>" + safe(value) + "</td>" : '<th scope="row">' + safe(value) + "</th>"
        ).join("") + "</tr>").join("") + "</tbody></table></div>";
}

function canvasFrame(canvas) {
    const w = canvas.clientWidth, h = canvas.clientHeight;
    if (!w || !h) return null;
    const ratio = window.devicePixelRatio || 1;
    const pixelsW = Math.round(w * ratio), pixelsH = Math.round(h * ratio);
    if (canvas.width !== pixelsW || canvas.height !== pixelsH) {
        canvas.width = pixelsW;
        canvas.height = pixelsH;
    }
    const ctx = canvas.getContext("2d");
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    ctx.clearRect(0, 0, w, h);
    ctx.font = '12px "Segoe UI", sans-serif';
    ctx.lineJoin = "round";
    return {ctx, w, h};
}

function plot(canvas, rawValues, duration, ticks, label, draw) {
    const f = canvasFrame(canvas);
    if (!f || !rawValues.length) return null;
    const {ctx,w,h} = f;
    const left = 13, right = w - 73, top = 25, bottom = h - 34;
    if (right <= left) return null;
    const lo = Math.min(...rawValues), hi = Math.max(...rawValues);
    const pad = Math.max((hi - lo) * .08, (hi || 1)*.001);
    const low = lo - pad, high = hi + pad;
    const x = step => left + step / duration * (right - left);
    const y = price => bottom - (price - low)/(high - low)*(bottom - top);

    const line = (x1,y1,x2,y2,color,dash=[]) => {
        ctx.beginPath(); ctx.setLineDash(dash); ctx.strokeStyle=color;
        ctx.moveTo(x1,y1); ctx.lineTo(x2,y2); ctx.stroke(); ctx.setLineDash([]);
    };
    ctx.lineWidth = 1;
    ctx.fillStyle = "#0d1723";
    ctx.fillRect(left,top,right-left,bottom-top);
    for (let i=0;i<=5;i++) {
        const price = low + (high-low)*i/5;
        line(left,y(price),right,y(price),"#293a4f");
        ctx.textAlign = "left";
        ctx.fillStyle = "#a1b2c5"; ctx.fillText(money(price),right+7,y(price)+4);
    }
    for (const tick of ticks) {
        line(x(tick),top,x(tick),bottom,"#293a4f");
        ctx.textAlign = tick === 0 ? "left" : tick === duration ? "right" : "center";
        ctx.fillStyle = "#a1b2c5"; ctx.fillText(label(tick),x(tick),bottom+19);
    }
    ctx.textAlign = "left";
    ctx.fillStyle="#a1b2c5"; ctx.fillText("USDC/ETH", left, 16);
    ctx.save();
    ctx.beginPath(); ctx.rect(left,top,right-left,bottom-top); ctx.clip();
    draw({ctx, x, y, line, left,right,top,bottom});
    ctx.restore();
    return {x,y,left,right,top,bottom,duration,
            minuteAt: pixel=>Math.max(0,Math.min(duration-1,
                Math.floor((pixel-left)/(right-left)*duration))),
            priceAt: pixel=>low+(bottom-pixel)/(bottom-top)*(high-low)};
}


function attachCrosshair(canvas, plotFor, clockFor) {
    const layer=document.createElement("div");
    layer.className="chart-crosshair";
    layer.hidden=true;
    layer.setAttribute("aria-hidden","true");
    const horizontal=document.createElement("i");
    const vertical=document.createElement("i");
    const price=document.createElement("span");
    const time=document.createElement("span");
    horizontal.className="crosshair-horizontal";
    vertical.className="crosshair-vertical";
    price.className="crosshair-price";
    time.className="crosshair-time";
    layer.append(horizontal,vertical,price,time);
    canvas.after(layer);
    let pointer=null;

    function clear() {
        pointer=null;
        layer.hidden=true;
    }

    function paint() {
        const plot=plotFor();
        if (!pointer || !plot) {layer.hidden=true;return;}
        const bounds=canvas.getBoundingClientRect();
        const x=pointer.x-bounds.left, y=pointer.y-bounds.top;
        if (x<plot.left || x>plot.right || y<plot.top || y>plot.bottom) {
            layer.hidden=true;
            return;
        }
        layer.hidden=false;
        layer.style.left=canvas.offsetLeft+"px";
        layer.style.top=canvas.offsetTop+"px";
        layer.style.width=bounds.width+"px";
        layer.style.height=bounds.height+"px";
        Object.assign(horizontal.style,{left:plot.left+"px",top:y+"px",width:plot.right-plot.left+"px"});
        Object.assign(vertical.style,{left:x+"px",top:plot.top+"px",height:plot.bottom-plot.top+"px"});
        price.textContent=money(plot.priceAt(y));
        time.textContent=clockFor(plot.minuteAt(x));
        price.style.left=(bounds.width-price.offsetWidth-2)+"px";
        price.style.top=Math.max(0,Math.min(bounds.height-price.offsetHeight,y-price.offsetHeight/2))+"px";
        time.style.left=Math.max(plot.left,Math.min(plot.right-time.offsetWidth,x-time.offsetWidth/2))+"px";
        time.style.top=plot.bottom+6+"px";
    }

    function track(event) {
        pointer={x:event.clientX,y:event.clientY};
        paint();
    }

    canvas.addEventListener("pointermove",track);
    canvas.addEventListener("pointerdown",track);
    canvas.addEventListener("pointerleave",event=>{if(event.pointerType!=="touch")clear();});
    canvas.addEventListener("pointercancel",clear);
    return {paint,clear};
}


function currentABM() {
    const ca = state.abm;
    const flat = byId("baseline").value === "flat";
    const path = ca.paths.find(item => item.id === Number(byId("path").value)) || ca.paths[0];
    const horizon = Number(byId("window").value);
    const level = byId("level").value || "medium";
    return {ca, flat, path, horizon, level, streams:flat ? ca.flat : path.series};
}

function outcomeStatus(outcome, key, targetStatus) {
    if (outcome.error) return "Lỗi mô phỏng";
    if (!outcome.complete) return "Thiếu thời gian";
    if (key !== "recovery" && !outcome.target) return statuses[targetStatus];
    const minute = outcome[key];
    if (minute != null) return "B +" + minute + " phút";
    return {touch:"Không chạm", break_at:"Không thủng", recovery:"Chưa hồi"}[key];
}


function abmClock(ca,minute) {
    const [h,m]=ca.branch.slice(11,16).split(":").map(Number);
    return hour((h*60+m+minute)%1440)+" UTC · B+"+minute;
}

function eventEvidence(ca,series,horizon,key) {
    const outcome=series.outcomes[horizon];
    const minute=outcome[key];
    if (minute==null || outcome.error || !outcome.complete) return null;
    if (key==="recovery") {
        const previous=series.bars[minute-2]?.[1], close=series.bars[minute-1]?.[1];
        if (previous==null || close==null) return null;
        return {minute,step:minute-.5,price:close,threshold:ca.source.upper,
                proof:"Hai giá đóng "+money(previous)+" và "+money(close)+" > "+money(ca.source.upper)};
    }
    const threshold=key==="touch"?ca.target?.upper:ca.target?.lower;
    const low=series.bars[minute]?.[0];
    if (low==null || threshold==null) return null;
    return {minute,step:minute+.5,price:low,threshold,
            proof:"Đáy "+money(low)+(key==="touch"?" ≤ ":" < ")+money(threshold)};
}

function hideABMPopup() {
    byId("abm-event-popup").hidden=true;
}

function showABMPopup(event) {
    const plot=state.abmPlot;
    const rect=event.currentTarget.getBoundingClientRect();
    const x=event.clientX-rect.left, y=event.clientY-rect.top;
    const radius=event.pointerType==="touch"?25:13;
    let nearest=null, distance=radius;
    for (const marker of state.abmMarkers || []) {
        const gap=Math.hypot(plot.x(marker.step)-x,plot.y(marker.price)-y);
        if (gap<distance) {nearest=marker;distance=gap;}
    }
    if (!nearest) {hideABMPopup();return;}
    const ca=state.abm;
    const related=state.abmMarkers.filter(item=>item.key===nearest.key && item.minute===nearest.minute);
    const popup=byId("abm-event-popup");
    popup.innerHTML="<strong>"+safe(eventTitle[nearest.key])+"</strong><span>"+
        safe(abmClock(ca,nearest.minute))+"</span>"+related.map(item=>
            '<div class="popup-series"><b>'+safe(item.name)+'</b><span>'+safe(item.proof)+" USDC/ETH</span></div>"
        ).join("");
    popup.hidden=false;
    const container=event.currentTarget.parentElement.getBoundingClientRect();
    const safeLeft=Math.max(5,rect.left-container.left+plot.left);
    const right=Math.min(container.width-6,rect.left-container.left+plot.right);
    const cursor=event.clientX-container.left;
    const preferred=cursor+16+popup.offsetWidth<=right ? cursor+16 : cursor-popup.offsetWidth-16;
    popup.style.left=Math.max(safeLeft,Math.min(container.width-popup.offsetWidth-6,preferred))+"px";
    const top=event.clientY-container.top+14;
    popup.style.top=Math.max(5,Math.min(container.height-popup.offsetHeight-5,top))+"px";
}


function renderABM() {
    if (!state.abm || state.tab !== "abm") return;
    hideABMPopup();
    const {ca, flat, path, horizon, level, streams} = currentABM();
    const shown = [["ABM tắt","off",streams.off],["ABM bật "+levels[level],"on",streams[level]]];
    if (state.reveal) shown.push(["Binance thật","binance",ca.binance]);
    byId("abm-case-label").textContent = ca.date === state.index.demo ? "Ca minh họa" : "";
    byId("binance-key").hidden = !state.reveal;
    byId("show-binance").textContent = state.reveal ? "Ẩn giá Binance thật" : "Hiện giá Binance thật";
    byId("show-binance").setAttribute("aria-pressed", String(state.reveal));
    byId("abm-annotation").textContent = "Mốc B · " + ca.branch.slice(11,16) + " UTC · " +
        (flat ? "Nền đi ngang" : "Đoạn nguồn " + path.donor.slice(0,10) + " lúc " + path.donor.slice(11,16) + " UTC");
    byId("abm-zones").textContent = "Nguồn " + bandName(ca.source.band) +
        (ca.target ? " · Đích " + bandName(ca.target.band) : "") + " · " + statuses[ca.status];
    byId("abm-thresholds").textContent=ca.target
        ? "Đích · Chạm ≤ "+money(ca.target.upper)+" · Thủng < "+money(ca.target.lower)+" USDC/ETH"
        : "Không có ngưỡng cụm đích. Có thể theo dõi hồi qua nguồn.";
    state.abmMarkers=[];
    byId("abm-events").innerHTML = shown.map(([name,kind,source]) => {
        const outcome = source.outcomes[horizon];
        const detail = Object.entries(eventTitle).map(([key,label]) => {
            const evidence=eventEvidence(ca,source,horizon,key);
            let status=outcomeStatus(outcome,key,ca.status), proof="";
            if (evidence) {
                state.abmMarkers.push({key,kind,name,...evidence});
                status=abmClock(ca,evidence.minute);
                proof=evidence.proof+" USDC/ETH";
            } else if (key==="touch" && outcome.complete && outcome.target && !outcome.error) {
                const lows=source.bars.slice(0,horizon).map(bar=>bar[0]);
                if (lows.length) {
                    const low=Math.min(...lows), threshold=ca.target.upper;
                    proof="Đáy thấp nhất "+money(low)+" · Còn cách "+money(low-threshold)+" USDC/ETH";
                }
            }
            return "<li>"+safe(label)+" · <strong>"+safe(status)+"</strong>"+
                (proof?'<small class="event-proof">'+safe(proof)+"</small>":"")+"</li>";
        }).join("");
        const financial = outcome.liquidations == null ? "" : "<li>" + money(outcome.liquidations) +
            " lượt thanh lý · " + money(outcome.repaid) + " USDC trả nợ</li>";
        const error = outcome.error ? '<li class="error">'+safe(outcome.error)+"</li>" : "";
        return "<section><h3>" + safe(name) + '</h3><ul class="event-list">' + detail + financial + error + "</ul></section>";
    }).join("");
    const zones = [[ca.source,colors.source], [ca.target,colors.target]].filter(([zone]) => zone);
    const prices = [ca.anchor, ...zones.flatMap(([zone]) => [zone.upper,zone.lower]),
        ...shown.flatMap(([,,line]) => line.bars.slice(0,horizon).flat())];
    const tick = horizon / 4;
    state.abmPlot = plot(byId("abm-chart"),prices,horizon,[0,tick,tick*2,tick*3,horizon],
         v => v===0 ? "B" : "+"+Math.round(v)+"p", ({ctx,x,y,line,left,right}) => {
        drawHeatCells(ca.cells,ctx,y,left,right);
        for (const [zone,color] of zones) {
            ctx.strokeStyle=color;
            ctx.setLineDash([5,4]);
            ctx.strokeRect(left+.5,y(zone.upper),right-left-1,y(zone.lower)-y(zone.upper));
            ctx.setLineDash([]);
        }
        for (const [,kind,source] of shown) {
            const data = source.bars.slice(0,horizon);
            const color = colors[kind];
            for (let i=0;i<data.length;i++) {
                if (i%2===0) line(x(i+.5),y(data[i][0]),x(i+.5),y(data[i][1]),color+"50");
            }
            ctx.lineWidth=2.3; ctx.strokeStyle=color;
            ctx.setLineDash(kind==="off" ? [6,4] : kind==="binance" ? [2,4] : []);
            ctx.beginPath();
            ctx.moveTo(x(0),y(ca.anchor));
            data.forEach(([_,close],i)=>ctx.lineTo(x(i+.5),y(close)));
            ctx.stroke(); ctx.setLineDash([]); ctx.lineWidth=1;
        }
        for (const marker of state.abmMarkers) {
            const at=x(marker.step), actual=y(marker.price), threshold=y(marker.threshold);
            const color=colors[marker.kind];
            line(at,actual,at,threshold,color,[3,2]);
            ctx.beginPath();ctx.arc(at,actual,4.5,0,Math.PI*2);
            ctx.fillStyle=color;ctx.fill();ctx.strokeStyle="#0b111a";ctx.stroke();
        }
    });
    state.abmCrosshair?.paint();
    showABMCell(state.abmCell);
    renderABMTables(ca, flat, horizon, level);
}

function renderABMTables(ca, flat, horizon, level) {
    const pathSet = flat ? [ca.flat] : ca.paths.map(item => item.series);
    byId("paths-title").textContent = flat ? "Đối chứng đi ngang" : "Cả 5 đường nền";
    const rows = Object.entries(eventTitle).map(([key,label]) => {
        const paired = pathSet.filter(series => ["off",level].every(run => {
            const o=series[run].outcomes[horizon];
            return o.complete && !o.error && (key==="recovery"||o.target);
        }));
        if (!paired.length) return [label,"—","—","0 / "+pathSet.length];
        const count = run => paired.filter(series => series[run].outcomes[horizon][key]!=null).length;
        return [label,count("off")+"/"+paired.length,count(level)+"/"+paired.length,
                paired.length+" / "+pathSet.length];
    });
    byId("path-results").innerHTML = table(["Sự kiện","Tắt","Bật","Đủ cặp"],rows);

    const sampleInfo = state.summary.sample;
    const isPrimary = horizon === 60 && level === "medium";
    const sensitivity = state.summary.sensitivity.windows[horizon].levels[level];
    const source = isPrimary ? state.summary.primary : sensitivity;
    const summaryRows = [["Chạm đích","touch"],["Thủng đích","break"],["Hồi qua nguồn","recovery"]].map(
        ([title,key]) => {
            const data=source[key];
            return [title,percent(data.off_mean_pct),percent(data.on_mean_pct),data.days + " ngày"];
        });
    const sample = source.touch.days;
    const condition = state.summary.match_on_hit_days;
    byId("study-results").innerHTML = table(["Sự kiện","Tắt","Bật","Mẫu"],summaryRows) +
        (isPrimary ? "<p>"+sampleInfo.screened+" ngày khảo sát → "+sampleInfo.branches+
          " ngày có mốc B → "+sampleInfo.targets+" ngày đo đích → "+sampleInfo.pairs+
          " cặp mô phỏng. Đo hồi trên "+sampleInfo.recovery+" ngày.</p>" : "") +
        "<p>Nền động · "+ (isPrimary ? "Kết quả chính" : "Độ nhạy trên cùng mẫu") + " · " + horizon +
        " phút · " + sample + " ngày có đích, " + sample*5 + " cặp đường nền.</p>" +
        (isPrimary ? "<p><strong>"+condition.hits+"/"+condition.paths+
         " (58%)</strong> chạm trong mô phỏng ở "+condition.days+" ngày Binance đã chạm đích.</p>" : "");
}

function syncABMControls() {
    const flat = byId("baseline").value === "flat";
    const sel = byId("level");
    const previous = sel.value || "medium";
    optionsFor(sel,Object.entries(levels).filter(([id])=>!flat||id!=="one_point_five"),
               flat && previous==="one_point_five" ? "medium" : previous);
    byId("path").disabled=flat;
    renderABM();
}

async function selectABM() {
    const request = ++state.abmRequest;
    state.reveal=false;
    state.abmCrosshair?.clear();
    state.abm=null;
    state.abmPlot=null;
    byId("abm-content").hidden=true;
    byId("abm-case-label").textContent="";
    byId("abm-retry").hidden=true;
    loadError(null);
    const selected = byId("abm-day").value;
    byId("abm-load-status").textContent="Đang tải ngày "+selected+"…";
    byId("show-binance").disabled = true;
    try {
        const data=await loadABMDay(selected);
        if (request!==state.abmRequest) return;
        if (data.date!==selected) throw new Error("Dữ liệu trả về khác ngày đã chọn.");
        state.abm=data;
        state.abmCell=null;
        optionsFor(byId("path"), data.paths.map(path => [path.id,"Đường "+path.id]),
                   [state.index.demo,"2025-11-21"].includes(data.date) ? state.index.demo_path : 1);
        byId("abm-content").hidden=false;
        byId("abm-load-status").textContent="";
        syncABMControls();
        byId("show-binance").disabled = false;
    } catch (error) {
        if (request!==state.abmRequest) return;
        byId("abm-content").hidden=true;
        byId("abm-load-status").textContent="Tải ngày "+selected+" thất bại. "+error.message;
        byId("abm-retry").hidden=false;
    }
}

function heatColor(value) {
    const max = state.index.max_debt || 1;
    const knee = state.index.heat_knee || max / 600;
    const t = Math.min(1, Math.max(0, Math.log1p(value / knee) / Math.log1p(max / knee)));
    const colors = [[18,31,48], [41,70,96], [54,132,119], [242,207,101]];
    const p = t * (colors.length-1), step = Math.min(colors.length-2, Math.floor(p));
    return "rgb(" + colors[step].map((n,i)=>Math.round(n+(colors[step+1][i]-n)*(p-step))).join(",") + ")";
}


function drawHeatCells(cells,ctx,y,left,right) {
    if (!Array.isArray(cells)) return;
    for (const cell of cells) {
        if (!cell.debt) continue;
        ctx.fillStyle=heatColor(cell.debt);
        ctx.fillRect(left,y(cell.upper),right-left,y(cell.lower)-y(cell.upper));
    }
}

function heatCellAt(event, plot, cells) {
    if (!plot || !Array.isArray(cells)) return -1;
    const rect=event.currentTarget.getBoundingClientRect();
    const x=event.clientX-rect.left;
    const y=event.clientY-rect.top;
    if (x<plot.left || x>plot.right || y<plot.top || y>plot.bottom) return -1;
    return cells.findIndex(cell=>y>=plot.y(cell.upper)&&y<plot.y(cell.lower));
}

function showABMCell(index) {
    const node=byId("abm-heat-detail");
    const cell=state.abm?.cells?.[index];
    const text=cell ? money(cell.lower)+"–"+money(cell.upper)+" USDC/ETH · "+
        money(cell.debt)+" USDC lúc 00:00 · "+money(cell.positions)+" vị thế" :
        (state.abm?.cells?.length ? "Dư nợ cố định tại 00:00 UTC · Rê chuột hoặc chạm ô để xem chi tiết."
         : "Chưa tải được ô giá chi tiết cho ngày này.");
    if(node.textContent!==text) node.textContent=text;
}


function showHeatCell(index) {
    const cell = state.history?.cells?.[index];
    const detail = byId("heat-cell-detail");
    if (!cell || index == null) {
        detail.textContent = state.history?.cells?.length
            ? "Rê chuột hoặc chạm một ô để xem dư nợ lúc 00:00 UTC."
            : "Chưa tải được ô giá chi tiết cho ngày này.";
        return;
    }
    const minute = state.history.bars.slice(0, state.frame).findIndex(bar =>
        index===0 ? bar[2] < cell.upper : bar[2] <= cell.upper);
    const result = minute >= 0 ? "Spot đã chạm lúc " + hour(minute) + " UTC" : "Spot chưa chạm";
    const label = money(cell.lower)+"–"+money(cell.upper)+" USDC/ETH · "+
        money(cell.debt)+" USDC lúc 00:00 · "+money(cell.positions)+" vị thế · "+result;
    if (detail.textContent !== label) detail.textContent = label;
}

function renderHistory() {
    if (!state.history || state.tab !== "history") return;
    const day = state.history;
    const picked = day.zones[Number(byId("history-band").value)];
    const shown = day.bars.slice(0,state.frame);
    const prices=[day.reference,...day.zones.flatMap(zone=>[zone.upper,zone.lower]),
                  ...shown.flatMap(bar=>[bar[1],bar[2]])];
    const plotted=plot(byId("history-chart"),prices,1440,[0,360,720,1080,1440],hour,
         ({ctx,x,y,line,left,right,top,bottom}) => {
        drawHeatCells(day.cells,ctx,y,left,right);
        for (const zone of day.zones) {
            line(left,y(zone.upper),right,y(zone.upper),zone===picked?"#f2ce77":"#31445b",
                 zone===picked?[4,4]:[]);
        }
        const selected = day.cells[state.heatCell];
        if (selected) {
            ctx.strokeStyle="#eaf2fa";
            ctx.strokeRect(left+.5,y(selected.upper),right-left-1,Math.max(1,y(selected.lower)-y(selected.upper)));
        }
        line(left,y(day.reference),right,y(day.reference),"#b7c5dd",[5,6]);
        const width=Math.max(.9,Math.min(4,(right-left)/1440*.75));
        for (let i=0;i<shown.length;i++) {
            const [open,high,low,close]=shown[i];
            const at=x(i+.5), shade=close>=open ? "#a1e5ba" : "#fa9a8e";
            line(at,y(high),at,y(low),shade);
            ctx.fillStyle=shade;
            ctx.fillRect(at-width/2,Math.min(y(open),y(close)),width,Math.max(1,Math.abs(y(close)-y(open))));
        }
        if (state.frame>0 && state.frame<1440) line(x(state.frame),top,x(state.frame),bottom,"#70ddf3",[4,4]);
        if (picked.touch!=null && state.frame>picked.touch) {
            const x0=x(picked.touch+.5);
            line(x0,top,x0,bottom,"#f2ce77",[3,4]);
            ctx.beginPath(); ctx.fillStyle="#f2ce77";
            ctx.arc(x0,y(picked.upper),4,0,Math.PI*2); ctx.fill();
        }
    });
    state.historyPlot = plotted;
    state.historyCrosshair?.paint();
    byId("clock").textContent=(state.frame ? hour(state.frame-1) : "00:00")+" UTC · "+state.frame+"/1.440 nến";
    byId("time").value=state.frame;
    const touched = picked.touch != null && state.frame > picked.touch;
    const result = touched ? "Chạm lúc "+hour(picked.touch)+" UTC" :
        state.frame===1440 ? "Không chạm trong 24 giờ" : "Chưa chạm tới thời điểm đang xem";
    const range=bandName(picked.band)+" · "+money(picked.lower)+"–"+money(picked.upper)+" USDC/ETH";
    const status=range+" · "+money(picked.debt)+" USDC dư nợ · "+result;
    const statusNode=byId("history-status");
    if (statusNode.textContent!==status) statusNode.textContent=status;
    showHeatCell(state.heatCell);
}

function pause() {
    if (state.playback != null) clearInterval(state.playback);
    state.playback=null;
    byId("play").textContent="Phát";
}

function setFrame(frame) {
    state.frame=frame;
    if (frame===1440) pause();
    renderHistory();
}

function playback() {
    if (state.playback != null) { pause(); return; }
    if (state.frame===1440) setFrame(0);
    state.playback=setInterval(()=>setFrame(Math.min(1440,state.frame+6)),120);
    byId("play").textContent="Tạm dừng";
}

async function selectHistory() {
    const request=++state.historyRequest;
    state.historyCrosshair?.clear();
    pause();
    loadError(null);
    byId("play").disabled=true;
    byId("time").disabled=true;
    const selected=byId("history-day").value;
    try {
        const data=await loadHistoryDay(selected);
        if (request!==state.historyRequest) return;
        state.history=data;
        state.heatCell=null;
        optionsFor(byId("history-band"),data.zones.map(zone => [zone.band,bandName(zone.band)]),0);
        byId("play").disabled=false;
        byId("time").disabled=false;
        setFrame(0);
    } catch(error) { if(request===state.historyRequest) loadError(error); }
}

function renderRates() {
    if (!state.summary) return;
    const period = byId("period").value;
    const scope = byId("scope");
    scope.options[1].disabled=period==="all";
    if (period==="all") scope.value="common";
    const rows=state.summary.rates.filter(row=>row.period===period && row.tercile_scope===scope.value &&
        row.volatility===byId("volatility").value && row.boundary===byId("boundary").value);
    const label = row => row.band==="all" ? "Gộp (mô tả)" : bandName(Number(row.band));
    const reportRow = row=>[label(row),row.low_hits+"/"+row.low_n+" · "+percent(row.low_rate_pct||null),
        row.high_hits+"/"+row.high_n+" · "+percent(row.high_rate_pct||null),
        row.high_minus_low_pp ? money(row.high_minus_low_pp)+" đpt" : "—",
        row.small_sample==="True" ? "Mẫu mỏng" : "—"];
    byId("history-results").innerHTML=table(["Dải","Nợ thấp","Nợ cao","Cao − thấp","Ghi chú"],
         [...rows.filter(row=>row.band!=="all"),...rows.filter(row=>row.band==="all")].map(reportRow));
}

async function switchTab(tab) {
    state.tab=tab;
    hideABMPopup();
    state.abmCrosshair?.clear();
    state.historyCrosshair?.clear();
    pause();
    loadError(null);
    for (const item of ["abm","history","demo"]) {
        byId(item+"-panel").hidden=tab!==item;
        byId(item+"-tab").setAttribute("aria-pressed",String(tab===item));
    }
    if (tab==="history") {
        if (!state.history) await selectHistory();
        renderHistory();
        renderRates();
    } else {
        renderABM();
    }
}

function wireEvents() {
    byId("abm-tab").addEventListener("click",()=>switchTab("abm"));
    byId("demo-tab").addEventListener("click",()=>switchTab("demo"));
    byId("history-tab").addEventListener("click",()=>switchTab("history"));
    byId("abm-day").addEventListener("change",selectABM);
    byId("abm-retry").addEventListener("click",selectABM);
    for (const button of document.querySelectorAll("[data-demo]")) {
        button.addEventListener("click",()=>{
            byId("baseline").value="dynamic";
            byId("window").value="60";
            byId("level").value="medium";
            byId("abm-day").value=button.dataset.demo;
            selectABM();
        });
    }
    byId("baseline").addEventListener("change",syncABMControls);
    for(const id of ["path","window","level"]) byId(id).addEventListener("change",renderABM);
    byId("show-binance").addEventListener("click",()=>{state.reveal=!state.reveal;renderABM();});
    const abmChart=byId("abm-chart");
    state.abmCrosshair=attachCrosshair(abmChart,()=>state.abmPlot,minute=>{
        const [h,m]=state.abm.branch.slice(11,16).split(":").map(Number);
        return hour((h*60+m+minute)%1440)+" UTC · B+"+minute;
    });
    const inspectABM=event=>{
        if (state.abmPlot) showABMPopup(event);
        state.abmCell=heatCellAt(event,state.abmPlot,state.abm?.cells);
        showABMCell(state.abmCell);
    };
    abmChart.addEventListener("pointermove",inspectABM);
    abmChart.addEventListener("click",inspectABM);
    abmChart.addEventListener("pointerdown",event=>{if(event.pointerType==="touch")inspectABM(event);});
    abmChart.addEventListener("pointerleave",event=>{if(event.pointerType!=="touch")hideABMPopup();});
    abmChart.addEventListener("pointercancel",hideABMPopup);
    abmChart.addEventListener("keydown", event=>{
        if (!state.abmPlot || !["ArrowDown","ArrowUp"].includes(event.key)) return;
        event.preventDefault();
        const cells=state.abm.cells, plot=state.abmPlot;
        const visible=cells.map((cell,index)=>({cell,index})).filter(({cell})=>
            plot.y(cell.lower)>plot.top && plot.y(cell.upper)<plot.bottom);
        if (!visible.length) return;
        const current=visible.findIndex(({index})=>index===state.abmCell);
        const next=Math.max(0,Math.min(visible.length-1,
             current<0?0:current+(event.key==="ArrowDown"?1:-1)));
        state.abmCell=visible[next].index;
        showABMCell(state.abmCell);
    });
    byId("history-day").addEventListener("change",selectHistory);
    byId("history-band").addEventListener("change",renderHistory);
    byId("play").addEventListener("click",playback);
    byId("restart").addEventListener("click",()=>{pause();setFrame(0);});
    byId("time").addEventListener("input",event=>{pause();setFrame(Number(event.target.value));});
    const chart=byId("history-chart");
    state.historyCrosshair=attachCrosshair(chart,()=>state.historyPlot,minute=>hour(minute)+" UTC");
    const cellAt=event=>heatCellAt(event,state.historyPlot,state.history?.cells);
    chart.addEventListener("pointermove",event=>{
        const index=cellAt(event);
        if (index!==state.heatCell) {state.heatCell=index; renderHistory();}
    });
    chart.addEventListener("click",event=>{
        const index=cellAt(event);
        if (index<0) return;
        state.heatCell=index;
        byId("history-band").value=Math.floor(index/10);
        renderHistory();
    });
    chart.addEventListener("keydown",event=>{
        if (!state.history?.cells?.length || !["ArrowDown","ArrowUp"].includes(event.key)) return;
        event.preventDefault();
        const current=state.heatCell>=0 && state.heatCell!=null ? state.heatCell : Number(byId("history-band").value)*10;
        state.heatCell=Math.max(0,Math.min(state.history.cells.length-1,
            current+(event.key==="ArrowDown"?1:-1)));
        byId("history-band").value=Math.floor(state.heatCell/10);
        renderHistory();
    });
    for(const id of ["period","volatility","boundary","scope"]) byId(id).addEventListener("change",renderRates);
    new ResizeObserver(()=>{renderABM();renderHistory();}).observe(document.querySelector("main"));
}

async function init() {
    [state.index,state.summary] = await Promise.all([getData("data/index.json"),getData("data/summary.json")]);
    optionsFor(byId("abm-day"), state.index.abm.map(day=>[day,day]), state.index.demo);
    optionsFor(byId("history-day"), state.index.history.map(day=>[day,day]), state.index.demo);
    const max = state.index.max_debt || 1;
    const knee = state.index.heat_knee || max / 600;
    const labels=[0,.33,.66,1].map(t=>knee*Math.expm1(t*Math.log1p(max/knee)));
    const legend='<div>Dư nợ USDC · ô 0,1%</div><i></i><div>'+
        labels.map(n=>"<span>"+safe(compact.format(n))+"</span>").join("")+"</div>";
    for(const id of ["heat-key","abm-heat-key"]) byId(id).innerHTML=legend;
    wireEvents();
    await selectABM();
}

init().catch(loadError);

