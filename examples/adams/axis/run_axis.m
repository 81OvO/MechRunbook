function samples = run_axis(installation,folder,library)
% Use a new supervised MATLAB process for each prepared case.
narginchk(3,3);
here = fileparts(mfilename('fullpath'));
bridge = fullfile(here,'..','..','..','native','controls');
installation = char(installation);
library = char(library);
folder = char(folder);
work = fullfile(folder,'model');
config = fullfile(folder,'config.json');
p = jsondecode(fileread(fullfile(folder,'plant.json')));
assert(strcmp(computer('arch'),'win64') && isfile(library) && isfolder(installation));
assert(isfile(fullfile(work,'screw_axis.adm')) && islogical(p.closed) && isscalar(p.closed));
r = p.m_per_rad;
assert(isfinite(r) && abs(r) > 1e-6 && abs(r*2000*pi - p.mechanism.lead_mm_rev) < 1e-10);
model = 'mrScrewServo';
slx = fullfile(folder,[model '.slx']);
csv = fullfile(folder,'samples.csv');
assert(~bdIsLoaded(model) && ~isfile(slx) && ~isfile(csv),'Use a fresh case and host.');
old = {pwd,path,getenv('PATH'),getenv('MSC_CONTROLS_SOLVER_SELECT'), ...
    getenv('MR_AXIS_ROOT'),getenv('MR_AXIS_CASE')};
restore = onCleanup(@() restoreEnvironment(old));
addpath(bridge);
setenv('MSC_CONTROLS_SOLVER_SELECT','CXX');
setenv('MR_AXIS_ROOT',installation);
setenv('MR_AXIS_CASE',folder);
setenv('PATH',strjoin({fullfile(installation,'win64'), ...
    fullfile(installation,'controls','win64'),old{3}},pathsep));
NET.addAssembly(library);
cfg = MechRunbook.Controls.Definition.Load(config);
h = double(cfg.Interval);
assert(cfg.InputCount == 2 && cfg.OutputCount == 3 && strcmp(char(cfg.Model),'screw_axis'));
assert(ismember(h,[0.001 0.0005]) && double(cfg.Steps)==round(0.9/h));
load_system('simulink');
cd(folder);
new_system(model);
discard = onCleanup(@() close_system(model,0));
set_param(model,'SolverType','Fixed-step','Solver','FixedStepDiscrete', ...
    'FixedStep',num(h),'StartTime','0','StopTime',num(h*double(cfg.Steps)), ...
    'SimulationMode','normal','SaveTime','on','TimeSaveName','tgrid','ReturnWorkspaceOutputs','on');

% Signed angle-domain PD. The speed estimate uses only committed measurements.
step(model,'Advance',h,0.020,0,0.003);
step(model,'Reverse',h,0.250,0,-0.005);
combine(model,'Target','++',{'Advance','Reverse'});
step(model,'Enable',h,0.500,1,double(p.closed));
step(model,'Load',h,0.500,0,-40);
step(model,'Unload',h,0.600,0,40);
combine(model,'Disturbance','++',{'Load','Unload'});
delay(model,'Sense',h);
delay(model,'Older',h);
delay(model,'PreviousCurrent',h);
wire(model,'Sense','Older',1);
combine(model,'PositionChange','+-',{'Sense','Older'});
gain(model,'Speed','PositionChange',1/h);
gain(model,'Omega','Speed',1/r);
combine(model,'Error','+-',{'Target','Sense'});
gain(model,'AngleError','Error',1/r);
gain(model,'Proportional','AngleError',2);
gain(model,'Damping','Omega',0.018);
combine(model,'Request','+-',{'Proportional','Damping'});
add_block('simulink/Discontinuities/Saturation',[model '/Supply'],'LowerLimit','-12','UpperLimit','12');
wire(model,'Request','Supply',1);
add_block('simulink/Math Operations/Product',[model '/Voltage'],'Inputs','**');
wire(model,'Supply','Voltage',1);
wire(model,'Enable','Voltage',2);

% Equivalent DC armature with constant voltage and speed over one interval.
R = 2; L = 0.004; Kt = 0.05; Ke = 0.05;
a = exp(-R*h/L);
gain(model,'BackEMF','Omega',Ke);
combine(model,'Armature','+-',{'Voltage','BackEMF'});
gain(model,'Increment','Armature',(1-a)/R);
gain(model,'Memory','PreviousCurrent',a);
combine(model,'Current','++',{'Increment','Memory'});
wire(model,'Current','PreviousCurrent',1);
gain(model,'Torque','Current',Kt);
add_block('simulink/Signal Routing/Mux',[model '/Commands'],'Inputs','2');
wire(model,'Torque','Commands',1);
wire(model,'Disturbance','Commands',2);

% Keep the saved diagram free of installation-specific absolute paths.
args = ['fullfile(getenv(''MR_AXIS_CASE''),''config.json''),getenv(''MR_AXIS_ROOT''),' ...
    'fullfile(getenv(''MR_AXIS_CASE''),''model''),100'];
plant = [model '/Adams'];
add_block('built-in/M-S-Function',plant);
if isfield(get_param(plant,'ObjectParameters'),'MSFcnName')
    entry = 'MSFcnName';
else
    entry = 'FunctionName';
end
set_param(plant,entry,'mr_adams_aei_refined','Parameters',args);
wire(model,'Commands','Adams',1);
add_block('simulink/Signal Routing/Demux',[model '/Sensors'],'Outputs','3');
wire(model,'Adams','Sensors',1);
wire(model,'Sensors','Sense',1);
gain(model,'Angle','Sensors',1/r);

names = {'Target','Sensors','Sense','Speed','Angle','Omega','Voltage','Current','Torque', ...
    'Disturbance','Sensors','Sensors','Enable'};
add_block('simulink/Signal Routing/Mux',[model '/Log'],'Inputs',num(numel(names)));
for k = 1:numel(names)
    if k == 11 || k == 12
        add_line(model,['Sensors/' num(k-9)],['Log/' num(k)]);
    else
        wire(model,names{k},'Log',k);
    end
end
add_block('simulink/Sinks/To Workspace',[model '/Observe'], ...
    'VariableName','trace','SaveFormat','Array','MaxDataPoints','inf');
wire(model,'Log','Observe',1);
Simulink.BlockDiagram.arrangeSystem(model);
set_param(model,'ZoomFactor','80');
save_system(model,slx);
cd(work);
out = sim(model);
raw = [out.tgrid(:) out.trace];
ticks = (0:double(cfg.Steps))';
assert(isequal(size(raw),[numel(ticks) 14]) && all(isfinite(raw(:))));
assert(max(abs(raw(:,1)-ticks*h)) < h*1e-7,'Unexpected sample grid.');
assert(max(abs(raw(:,10)/r-raw(:,12))) < 1e-7,'Drive force mismatch.');
assert(max(abs(raw(:,11)-raw(:,13))) < 1e-7,'Disturbance mismatch.');
assert(isequal(raw(:,4),[0;raw(1:end-1,3)]),'Feedback is not delayed by one tick.');
assert(isfile(fullfile(work,'screw_axis.msg')) && isfile(fullfile(work,'screw_axis.req')));
columns = {'t_s','target_m','position_m','feedback_m','speed_m_s','angle_rad','omega_rad_s', ...
    'voltage_V','current_A','torque_Nm','load_N','drive_echo_N','load_echo_N','enabled'};
samples = array2table(raw,'VariableNames',columns);
% Preserve exact changes in the input vector for independent edge counting.
fid = fopen(csv,'wt');
assert(fid >= 0);
finish = onCleanup(@() fclose(fid));
fprintf(fid,'%s\n',strjoin(columns,','));
fprintf(fid,[repmat('%.17g,',1,13) '%.17g\n'],raw.');
end

function step(model,name,h,t,before,after)
add_block('simulink/Sources/Step',[model '/' name], ...
    'Time',num(round(t/h)*h),'Before',num(before),'After',num(after),'SampleTime',num(h));
end

function delay(model,name,h)
add_block('simulink/Discrete/Unit Delay',[model '/' name],'InitialCondition','0','SampleTime',num(h));
end

function gain(model,name,source,value)
add_block('simulink/Math Operations/Gain',[model '/' name],'Gain',num(value));
wire(model,source,name,1);
end

function combine(model,name,signs,sources)
add_block('simulink/Math Operations/Sum',[model '/' name],'Inputs',signs);
for k = 1:numel(sources)
    wire(model,sources{k},name,k);
end
end

function wire(model,source,sink,port)
add_line(model,[source '/1'],[sink '/' num(port)]);
end

function s = num(value)
s = sprintf('%.17g',value);
end

function restoreEnvironment(old)
cd(old{1});
path(old{2});
setenv('PATH',old{3});
setenv('MSC_CONTROLS_SOLVER_SELECT',old{4});
setenv('MR_AXIS_ROOT',old{5});
setenv('MR_AXIS_CASE',old{6});
end
