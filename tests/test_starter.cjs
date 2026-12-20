// Run with Node 20+ from the repository root. All data is synthetic.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('tools/Start Here.html', 'utf8')
  .split('// Read only the selected disc')[1].split('const urls=[]')[0];
const api = vm.runInNewContext('// '+source+'\n;({disc,validate,groups,archive,directory})',
                               {Blob, TextDecoder, TextEncoder});

function image(part = 0) {
  const raw = Buffer.alloc(part+2048*43);
  const offset = sector => part+sector*2048;
  raw.write('MICROSOFT*XBOX*MEDIA',offset(32));
  raw.writeUInt32LE(35,offset(32)+20);
  raw.writeUInt32LE(2048,offset(32)+24);
  function entry(at, name, sector, size, next, attr=0) {
    raw.writeUInt16LE(next,at+2);
    raw.writeUInt32LE(sector,at+4);
    raw.writeUInt32LE(size,at+8);
    raw[at+12]=attr;
    raw[at+13]=name.length;
    raw.write(name,at+14);
  }
  entry(offset(35),'default.xex',40,96,12);
  entry(offset(35)+48,'gen',36,2048,0,16);
  entry(offset(36),'main_xbox.hdr',41,4,12);
  entry(offset(36)+48,'main_xbox_0.ark',42,9,0);
  [0x58455832,1,96,0,0,1,0x40006,32].forEach((v,i)=>raw.writeUInt32BE(v,offset(40)+4*i));
  raw.writeUInt32BE(0x454108b1,offset(40)+44);
  raw.write('head',offset(41));
  raw.write('123456789',offset(42));
  return raw;
}

(async()=>{
  const parse = data=>api.disc(new Blob([data]));
  const files=await parse(image(0x20600));
  assert.equal(await api.validate(files),109);
  const folder=api.directory(files.map(e=>Object.assign(e.file,{webkitRelativePath:'Game/'+e.name})));
  assert.equal(await api.validate(folder),109);
  const groups=api.groups(folder,100);
  assert.equal(groups.length,2);
  const zip=Buffer.from(await (await api.archive(groups[1],()=>{})).arrayBuffer());
  assert.equal(zip.readUInt32LE(0),0x04034b50);
  assert.equal(zip.readUInt32LE(14),0xcbf43926);
  assert.equal(zip.readUInt32LE(zip.length-22),0x06054b50);
  assert(zip.includes('Games/xbox360/Beatles-Rock-Band/gen/main_xbox_0.ark'));
  const loop=image();
  loop.writeUInt16LE(12,35*2048+48+2);
  await assert.rejects(parse(loop),/invalid data/);
  await assert.rejects(parse(image().subarray(0,42*2048)),/invalid data/);
  const wrong=image();
  wrong.writeUInt32BE(0,40*2048+44);
  await assert.rejects(api.validate(await parse(wrong)),/Wrong game/);
  await assert.rejects(api.validate(files.slice(0,2)),/Missing game data/);
  await assert.rejects(api.validate([...files,{name:'../file',file:new Blob()}]),/Invalid file name/);
  await assert.rejects(api.validate([...files,{...files[0],name:'DEFAULT.XEX'}]),/Duplicate/);
  console.log('PASS disc image, folder, split ZIP, checksum, corrupt data, title ID and unsafe paths');
})().catch(error=>{ console.error(error); process.exitCode=1 });
